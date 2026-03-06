# AIOps Jenkins Diagnosis

Production-grade AI-powered system that automatically diagnoses Jenkins build failures using RAG pipelines, multi-agent AI, and vector search over massive logs (10GB+).

Reduces MTTR by automating CI/CD root-cause analysis across multiple Jenkins instances.

---

## Table of Contents

- [System Architecture](#system-architecture)
- [Architecture Diagram](#architecture-diagram)
- [Component Design](#component-design)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [End-to-End Setup](#end-to-end-setup)
- [End-to-End Execution Flow](#end-to-end-execution-flow)
- [API Reference](#api-reference)
- [CLI Reference](#cli-reference)
- [Streamlit Chat UI](#streamlit-chat-ui)
- [AI / RAG Pipeline](#ai--rag-pipeline)
- [Multi-Agent System](#multi-agent-system)
- [Log Chunking Strategy](#log-chunking-strategy)
- [PostgreSQL + pgvector Schema](#postgresql--pgvector-schema)
- [Self-Learning System](#self-learning-system)
- [Testing](#testing)
- [Kubernetes Deployment](#kubernetes-deployment)
- [Helm Deployment](#helm-deployment)
- [Observability](#observability)
- [Security](#security)
- [Scalability](#scalability)
- [Configuration Reference](#configuration-reference)
- [Troubleshooting](#troubleshooting)
- [Future Roadmap](#future-roadmap)

---

## System Architecture

```
                         +---------------------+
                         |  Jenkins Instances   |
                         |  (1..N clusters)     |
                         +----------+----------+
                                    |
                     Webhook POST / API Polling
                                    |
         +--------------------------+--------------------------+
         |                                                     |
         v                                                     v
+--------+---------+                                +----------+---------+
| Webhook Handler  |                                | Polling Service    |
| /webhooks/jenkins|                                | (30s interval)     |
+--------+---------+                                +----------+---------+
         |                                                     |
         +---------------------+-------------------------------+
                               |
                               v
                  +------------+-------------+
                  |   Log Collector Service   |
                  |   (Streaming Download)    |
                  |   10MB flush intervals    |
                  |   Never loads full file   |
                  +------------+-------------+
                               |
                    Kafka: jenkins-logs
                               |
              +----------------+----------------+
              |                                 |
              v                                 v
   +----------+-----------+          +----------+-----------+
   |  MinIO / S3 Storage  |          |  Log Processor       |
   |  Raw log persistence |          |  Stream -> Chunk ->  |
   |  logs/{job}/{build}/ |          |  Embed -> Store      |
   +----------------------+          +----------+-----------+
                                                |
                                     +----------+-----------+
                                     |                      |
                                     v                      v
                            +--------+-------+    +---------+--------+
                            | Embedding      |    | PostgreSQL + pgvector |
                            | Generator      |    | 384-dim cosine   |
                            | MiniLM-L6-v2   |    | Filtered indexes |
                            +----------------+    +---------+--------+
                                                            |
                                                            v
                                               +------------+-------------+
                                               |   AI Diagnosis Engine    |
                                               |   (RAG Pipeline)         |
                                               |                          |
                                               |  1. Retrieve error chunks|
                                               |  2. Search history       |
                                               |  3. Query knowledge base |
                                               |  4. LLM root-cause      |
                                               |  5. Parse diagnosis      |
                                               +------------+-------------+
                                                            |
                            +-------------------------------+-------------------------------+
                            |                               |                               |
                            v                               v                               v
                   +--------+-------+    +--------+-------+    +--------+-------+    +--------+-------+
                   |  REST API      |    |  Streamlit UI  |    |  CLI Client    |    |  Chat Interface|
                   |  FastAPI       |    |  localhost:8501 |    |  Typer + Rich  |    |  RAG-powered   |
                   |  /api/v1/*     |    |  Build picker  |    |  aiops <cmd>   |    |  /api/v1/chat  |
                   +----------------+    +----------------+    +----------------+    +----------------+
```

---

## Architecture Diagram

### High-Level Data Flow

```
+------------------------------------------------------------------+
|                        INGESTION LAYER                           |
|                                                                  |
|  Jenkins --> Webhook/Poll --> Log Collector --> MinIO (raw logs)  |
|                                    |                             |
|                              Kafka Queue                         |
+----------------------------------+-------------------------------+
                                   |
+----------------------------------v-------------------------------+
|                       PROCESSING LAYER                           |
|                                                                  |
|  MinIO --> Stream Reader --> Chunking Engine --> Embedding Gen    |
|                                                      |           |
|  - 150-line windows           - Stage-aware          |           |
|  - 10-line overlap            - Stack trace aware    |           |
|  - Severity detection         - MiniLM-L6-v2        |           |
+----------------------------------+-------------------------------+
                                   |
+----------------------------------v-------------------------------+
|                        STORAGE LAYER                             |
|                                                                  |
|  PostgreSQL + pgvector                                           |
|  +-----------------------------------------------------------+  |
|  | Table: log_chunks                                          |  |
|  | embedding vector(384), job_name, build_number, severity    |  |
|  | HNSW cosine index                                          |  |
|  +-----------------------------------------------------------+  |
|  | Table: historical_incidents                                |  |
|  | embedding vector(384), error_category, job_name            |  |
|  | HNSW cosine index                                          |  |
|  +-----------------------------------------------------------+  |
|  | Tables: builds, diagnosis_results, chat_sessions           |  |
|  | Relational metadata, persistent sessions, audit trail      |  |
|  +-----------------------------------------------------------+  |
+----------------------------------+-------------------------------+
                                   |
+----------------------------------v-------------------------------+
|                      INTELLIGENCE LAYER                          |
|                                                                  |
|  RAG Diagnosis Engine                                            |
|  +-----------------------------------------------------------+  |
|  |  Error Chunks --> Historical Search --> KB Lookup          |  |
|  |       |                |                   |               |  |
|  |       +--------+-------+-------------------+               |  |
|  |                |                                           |  |
|  |                v                                           |  |
|  |         LLM (Claude / GPT / Local)                        |  |
|  |                |                                           |  |
|  |                v                                           |  |
|  |         DiagnosisResult (JSON)                             |  |
|  +-----------------------------------------------------------+  |
|                                                                  |
|  Multi-Agent System (LangGraph)                                  |
|  +-----------------------------------------------------------+  |
|  |  +-------+ +-------+ +-------+ +-------+ +-------+        |  |
|  |  | Log   | |Infra  | |Depend | | Test  | |Build  |        |  |
|  |  |Agent  | |Agent  | |Agent  | |Agent  | |Agent  |        |  |
|  |  +---+---+ +---+---+ +---+---+ +---+---+ +---+---+        |  |
|  |      |         |         |         |         |             |  |
|  |      +----+----+----+----+----+----+----+----+             |  |
|  |           |                                                |  |
|  |           v                                                |  |
|  |     Synthesizer Agent --> Final Diagnosis                  |  |
|  +-----------------------------------------------------------+  |
+----------------------------------+-------------------------------+
                                   |
+----------------------------------v-------------------------------+
|                       INTERFACE LAYER                             |
|                                                                  |
|  FastAPI REST   |  Streamlit UI  |  Typer CLI  |  Prometheus     |
|  POST /analyze  |  localhost:8501 |  aiops diag |  GET /metrics  |
+------------------------------------------------------------------+
```

### Kubernetes Deployment Topology

```
+------------------------------------------------------------------+
|                    Namespace: aiops                               |
|                                                                  |
|  +-----------+  +-----------+  +-----------+  +-----------+      |
|  | API       |  | API       |  | API       |  | Ingress   |      |
|  | Pod (1)   |  | Pod (2)   |  | Pod (3)   |  | Controller|      |
|  +-----------+  +-----------+  +-----------+  +-----------+      |
|       HPA: 2-10 replicas, 70% CPU target                        |
|                                                                  |
|  +-----------+  +-----------+  +-----------+                     |
|  | Log       |  | Log       |  | Log       |                     |
|  | Processor |  | Processor |  | Processor |                     |
|  | Pod (1)   |  | Pod (2)   |  | Pod (3)   |                     |
|  +-----------+  +-----------+  +-----------+                     |
|       HPA: 2-20 replicas, 75% CPU target                        |
|                                                                  |
|  +-----------+  +-----------+                                    |
|  | Embedding |  | Embedding |                                    |
|  | Worker(1) |  | Worker(2) |    +----------+  +----------+      |
|  +-----------+  +-----------+    | Log      |  | Log      |      |
|       HPA: 1-10 replicas        | Coll.(1) |  | Coll.(2) |      |
|                                  +----------+  +----------+      |
|                                                                  |
|  +--------------------+  +------------+  +----------+            |
|  | PostgreSQL + pgvector |  | Kafka      |  | Redis    |            |
|  | 50Gi PVC           |  | (external) |  | (cache)  |            |
|  +--------------------+  +------------+  +----------+            |
+------------------------------------------------------------------+
```

---

## Component Design

| Component | Source | Responsibility |
|---|---|---|
| **Config** | `src/config/settings.py` | Pydantic Settings with env-based config, LRU cached singleton |
| **Schemas** | `src/models/schemas.py` | 15 Pydantic models: `LogChunk`, `DiagnosisResult`, `JenkinsBuild`, etc. |
| **Jenkins Client** | `src/jenkins/client.py` | Async HTTP streaming client, retry logic, multi-instance support |
| **Webhook Handler** | `src/jenkins/webhook.py` | HMAC-verified webhook endpoint for real-time failure detection |
| **Error Patterns** | `src/jenkins/models.py` | Regex patterns for 8 error categories (compilation, docker, k8s, etc.) |
| **Log Collector** | `src/ingestion/collector.py` | Streams logs from Jenkins to MinIO in 10MB flush intervals |
| **Log Streamer** | `src/ingestion/stream.py` | Line-by-line async iterator over stored objects, batched yields |
| **Log Processor** | `src/ingestion/processor.py` | Orchestrates: stream -> chunk -> embed -> vector store |
| **Chunking Engine** | `src/chunking/engine.py` | Stage-aware, stack-trace preserving, 150-line windows, 10-line overlap |
| **Embedding Gen** | `src/embeddings/generator.py` | `all-MiniLM-L6-v2`, 384-dim, async batch via thread pool |
| **Vector Store** | `src/vectordb/pgvector.py` | pgvector with cosine similarity, HNSW indexes, SQL filtering |
| **Storage** | `src/storage/minio_client.py` | S3/MinIO with streaming upload/download, append support |
| **Kafka Queue** | `src/queue/kafka.py` | Async producer/consumer with LZ4 compression |
| **AI Engine** | `src/ai/engine.py` | RAG pipeline: retrieve -> search history -> KB -> LLM -> parse |
| **AI Agents** | `src/ai/agents.py` | LangGraph 5-agent system with synthesizer |
| **Knowledge Base** | `src/ai/knowledge.py` | Markdown-based KB with keyword + semantic search |
| **Prompts** | `src/ai/prompts.py` | Structured prompt templates for each agent and pipeline step |
| **API** | `src/api/main.py` | FastAPI with lifespan, CORS, Prometheus, JWT auth |
| **Auth** | `src/api/auth.py` | JWT tokens, bcrypt passwords, RBAC scope checks |
| **Middleware** | `src/api/middleware.py` | Request metrics, correlation IDs, structured logging |
| **CLI** | `cli/main.py` | Typer + Rich: `diagnose`, `failures`, `chat`, `collect`, `search` |
| **Workers** | `workers/` | 3 Kafka-backed workers: log_collector, log_processor, embedding_worker |
| **Metrics** | `src/observability/metrics.py` | 15 Prometheus metrics: latency histograms, counters, gauges |
| **Tracing** | `src/observability/tracing.py` | OpenTelemetry with OTLP gRPC exporter |

---

## Technology Stack

| Category | Technology | Purpose |
|---|---|---|
| **Language** | Python 3.11+ | Core runtime |
| **API Framework** | FastAPI + Uvicorn | Async REST API with auto OpenAPI docs |
| **AI Orchestration** | LangGraph + LangChain | Multi-agent workflow and LLM abstraction |
| **LLM Providers** | Hugging Face / Anthropic Claude / OpenAI / Ollama | Pluggable root-cause analysis |
| **Embeddings** | Sentence Transformers (MiniLM-L6-v2) | 384-dim log chunk embeddings |
| **Vector Database** | PostgreSQL/pgvector | Filtered semantic search with payload indexes |
| **Object Storage** | MinIO / S3 | Raw log persistence for 10GB+ files |
| **Message Queue** | Apache Kafka | Distributed event streaming between workers |
| **Cache** | Redis | Session store, rate limiting |
| **Data Validation** | Pydantic v2 | Request/response models, settings |
| **Auth** | python-jose + passlib | JWT tokens with RBAC |
| **CLI** | Typer + Rich | Interactive terminal client |
| **Observability** | Prometheus + OpenTelemetry + Grafana | Metrics, tracing, dashboards |
| **Logging** | structlog | Structured JSON logging |
| **Containers** | Docker | Multi-stage builds, non-root |
| **Orchestration** | Kubernetes + Helm | Production deployment with HPA |

---

## Project Structure

```
ai-ops/
|-- pyproject.toml                      # Project deps and config
|-- .env.example                        # Environment variable template
|-- docker-compose.yml                  # Local dev stack (all services)
|
|-- src/
|   |-- config/
|   |   +-- settings.py                 # Pydantic Settings (env-based)
|   |-- models/
|   |   +-- schemas.py                  # 15 Pydantic data models
|   |-- jenkins/
|   |   |-- client.py                   # Async Jenkins API client (streaming)
|   |   |-- webhook.py                  # Webhook handler with HMAC verification
|   |   +-- models.py                   # Error pattern regexes (8 categories)
|   |-- ingestion/
|   |   |-- collector.py                # Log collection service (stream to MinIO)
|   |   |-- stream.py                   # Memory-efficient line streaming
|   |   +-- processor.py                # Full pipeline: stream -> chunk -> embed -> store
|   |-- chunking/
|   |   +-- engine.py                   # Smart chunking (stage-aware, stack-trace safe)
|   |-- embeddings/
|   |   +-- generator.py                # Batch embedding with MiniLM-L6-v2
|   |-- db/
|   |   |-- engine.py                   # Async SQLAlchemy engine + session factory
|   |   +-- models.py                   # ORM models: builds, log_chunks, diagnosis_results, etc.
|   |-- vectordb/
|   |   +-- pgvector.py                 # pgvector store (cosine search, CRUD, metadata)
|   |-- storage/
|   |   +-- minio_client.py             # S3/MinIO with streaming support
|   |-- queue/
|   |   +-- kafka.py                    # Kafka producer + consumer
|   |-- ai/
|   |   |-- engine.py                   # RAG diagnosis engine
|   |   |-- agents.py                   # LangGraph multi-agent system
|   |   |-- prompts.py                  # All prompt templates
|   |   +-- knowledge.py                # Knowledge base manager
|   |-- api/
|   |   |-- main.py                     # FastAPI app factory + lifespan
|   |   |-- auth.py                     # JWT auth + RBAC
|   |   |-- middleware.py               # Metrics + correlation IDs
|   |   +-- routes/
|   |       |-- health.py               # /health, /ready
|   |       |-- builds.py               # Build info + log collection
|   |       |-- diagnosis.py            # AI analysis endpoints
|   |       +-- chat.py                 # Conversational debugging
|   +-- observability/
|       |-- metrics.py                  # 15 Prometheus metrics
|       +-- tracing.py                  # OpenTelemetry setup
|
|-- cli/
|   +-- main.py                         # CLI client (diagnose, chat, search)
|
|-- workers/
|   |-- log_collector.py                # Kafka worker: collect logs
|   |-- log_processor.py                # Kafka worker: process + embed logs
|   +-- embedding_worker.py             # Kafka worker: generate embeddings
|
|-- knowledge_base/
|   |-- maven.md                        # Maven troubleshooting KB
|   |-- docker.md                       # Docker troubleshooting KB
|   |-- kubernetes.md                   # Kubernetes troubleshooting KB
|   +-- general.md                      # General CI/CD troubleshooting KB
|
|-- tests/
|   |-- conftest.py                     # Fixtures (app, client, sample data)
|   |-- test_chunking.py                # Chunking engine tests
|   |-- test_jenkins.py                 # Error pattern tests
|   +-- test_diagnosis.py               # Diagnosis parsing tests
|
|-- jenkins/
|   |-- Dockerfile                      # Jenkins image with JCasC + plugins
|   |-- plugins.txt                     # Pre-installed Jenkins plugins
|   +-- config/
|       +-- casc.yaml                   # Configuration-as-Code: users + 5 demo jobs
|
|-- docker/
|   |-- Dockerfile.api                  # API image (multi-stage, non-root)
|   |-- Dockerfile.worker               # Worker image
|   |-- Dockerfile.cli                  # CLI image
|   +-- Dockerfile.streamlit            # Streamlit UI image
|
|-- streamlit_app/
|   +-- app.py                          # Streamlit chat UI (login, build picker, chat)
|
|-- k8s/
|   |-- namespace.yaml
|   |-- configmaps/config.yaml
|   |-- secrets/secrets.yaml
|   |-- deployments/
|   |   |-- api-gateway.yaml            # 3 replicas, HPA, topology spread
|   |   |-- log-collector.yaml          # 2 replicas
|   |   |-- log-processor.yaml          # 3 replicas, HPA
|   |   |-- embedding-service.yaml      # 2 replicas, HPA
|   |   |-- ai-engine.yaml              # 2 replicas
|   |   +-- postgres.yaml               # StatefulSet with pgvector
|   |-- services/services.yaml          # ClusterIP + LoadBalancer + Ingress
|   +-- hpa/autoscaling.yaml            # 3 HPAs with scale-up/down policies
|
|-- helm/aiops/
|   |-- Chart.yaml
|   |-- values.yaml                     # All configurable values
|   +-- templates/
|       |-- deployment.yaml             # API + 3 workers
|       |-- service.yaml
|       |-- configmap.yaml
|       |-- secret.yaml
|       |-- hpa.yaml
|       +-- ingress.yaml
|
+-- grafana/
    |-- prometheus.yml                  # Scrape config
    +-- dashboards/aiops.json           # 11-panel Grafana dashboard
```

---

## Prerequisites

| Requirement | Minimum Version |
|---|---|
| Python | 3.11+ |
| Docker | 24.0+ |
| Docker Compose | v2.20+ |
| kubectl (for K8s deploy) | 1.28+ |
| Helm (for Helm deploy) | 3.14+ |
| Jenkins instance | Included via docker-compose (or 2.400+ external) |

LLM provider — one of:
- Hugging Face API token (`HUGGINGFACE_API_TOKEN`) -- **recommended for free/open-source models**
- Anthropic API key (`ANTHROPIC_API_KEY`)
- OpenAI API key (`OPENAI_API_KEY`)
- Local Ollama instance at `localhost:11434`

---

## End-to-End Setup

### Step 1: Clone and configure

```bash
cd /path/to/ai-ops

# Create environment file from template
cp .env.example .env
```

Edit `.env` with your values:

```env
# Jenkins -- defaults work with the included docker-compose Jenkins
JENKINS_URL=http://localhost:8080
JENKINS_USERNAME=admin
JENKINS_API_TOKEN=admin

# Required: LLM provider (choose one: huggingface | anthropic | openai | local)
LLM_PROVIDER=huggingface
HUGGINGFACE_API_TOKEN=hf_your-token-here
LLM_MODEL=mistralai/Mistral-7B-Instruct-v0.3

# -- OR use Anthropic --
# LLM_PROVIDER=anthropic
# ANTHROPIC_API_KEY=sk-ant-your-key-here
# LLM_MODEL=claude-sonnet-4-20250514

# Leave defaults for local infra (PostgreSQL/pgvector, MinIO, Kafka, Redis)
```

### Step 2: Install Python dependencies

```bash
# Create virtual environment
python3.11 -m venv .venv
source .venv/bin/activate

# Install project + all dependencies
pip install -e ".[dev]"
```

### Step 3: Start Jenkins and infrastructure services

```bash
# Start everything: Jenkins, PostgreSQL/pgvector, MinIO, Kafka, Redis, Prometheus, Grafana, UI
docker-compose up -d jenkins postgres minio kafka redis prometheus grafana api streamlit
```

Jenkins takes ~2 minutes on first start (downloads plugins and configures jobs).

Verify services are running:

```bash
# Jenkins (wait for healthy status)
docker-compose ps jenkins
# Open http://localhost:8080 (admin / admin)
# You should see 5 pre-configured demo pipelines

# PostgreSQL connection
psql postgresql://aiops:aiops@localhost:5432/aiops

# MinIO console
# Open http://localhost:9001 (minioadmin / minioadmin)

# Kafka
docker-compose logs kafka | tail -5

# Grafana
# Open http://localhost:3001 (admin / admin)
```

### Pre-configured Jenkins demo pipelines

The local Jenkins comes with 5 seed jobs ready to test:

| Job Name | Result | Error Type | Purpose |
|---|---|---|---|
| `demo-success` | SUCCESS | -- | Baseline successful build |
| `demo-failure-maven` | FAILURE | Maven dependency not found | Test dependency analysis agent |
| `demo-failure-docker` | FAILURE | Docker base image missing | Test infrastructure analysis agent |
| `demo-failure-tests` | FAILURE | Unit test failures + stack traces | Test test-failure analysis agent |
| `demo-failure-k8s` | FAILURE | Kubernetes ImagePullBackOff | Test k8s analysis agent |

**Trigger a build from Jenkins UI:**
1. Open http://localhost:8080
2. Click a job (e.g. `demo-failure-maven`)
3. Click "Build Now"
4. The build runs and fails with realistic log output

### Step 4: Start the API server

```bash
# Run the FastAPI server
uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```

The API auto-initializes PostgreSQL tables (with pgvector extension) and MinIO bucket on startup.

Verify:

```bash
# Health check
curl http://localhost:8000/health

# Readiness (checks PostgreSQL)
curl http://localhost:8000/ready

# OpenAPI docs
# Open http://localhost:8000/docs
```

### Step 5: Start workers (optional, for Kafka-based processing)

```bash
# In separate terminals:
python -m workers.log_collector
python -m workers.log_processor
python -m workers.embedding_worker
```

### Step 6: Configure Jenkins webhook (optional)

In Jenkins > Manage Jenkins > Configure System > Notification Endpoints:

```
URL: http://your-server:8000/webhooks/jenkins
Event: Job Finalized
```

Or configure per-job in Jenkinsfile:

```groovy
post {
    failure {
        httpRequest url: 'http://your-server:8000/webhooks/jenkins',
            httpMode: 'POST',
            contentType: 'APPLICATION_JSON',
            requestBody: """{"name": "${env.JOB_NAME}", "url": "${env.BUILD_URL}", "build": {"number": ${env.BUILD_NUMBER}, "status": "FAILURE"}}"""
    }
}
```

---

## End-to-End Execution Flow

This section walks through the complete lifecycle of a build failure diagnosis, from detection to resolution.

### Flow 1: Webhook-Triggered (Automatic)

```
1. Jenkins build fails
   |
2. Jenkins sends POST to /webhooks/jenkins
   |  - Payload: { name, url, build: { number, status } }
   |  - HMAC signature verified against JENKINS_WEBHOOK_SECRET
   |
3. Webhook handler checks status == FAILURE
   |  - Enqueues (job_name, build_number) to in-process collection queue
   |
4. Log Collector streams console log from Jenkins API
   |  - GET /job/{job_name}/{build_number}/consoleText
   |  - Streamed in 1MB chunks (never loads full file)
   |  - Flushed to MinIO every 10MB
   |  - Path: logs/{job_name}/{build_number}/console.log
   |
5. Log Processing Pipeline runs
   |
   |-- 5a. Stream Reader yields batches of 1000 lines
   |
   |-- 5b. Chunking Engine processes each batch
   |        - Detects pipeline stages: [Pipeline] { (Build) }
   |        - Detects stack traces: preserves complete traces
   |        - Detects severity: ERROR > WARNING > INFO
   |        - Emits LogChunks (150 lines, 10-line overlap)
   |
   |-- 5c. Embedding Generator batches chunks (64 per batch)
   |        - Model: all-MiniLM-L6-v2 (384 dimensions)
   |        - Runs in thread pool (async-friendly)
   |
   |-- 5d. pgvector store upserts chunks + embeddings into PostgreSQL
            - Batch upsert (100 points per batch)
            - Indexed by: job_name, build_number, stage, severity
```

### Flow 2: API-Triggered Diagnosis

```bash
# Step 1: Authenticate
TOKEN=$(curl -s -X POST http://localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "changeme"}' | jq -r .access_token)

# Step 2: Trigger log collection (if not already collected)
curl -X POST http://localhost:8000/api/v1/builds/my-pipeline/142/collect \
  -H "Authorization: Bearer $TOKEN"
# Response: {"status": "queued", "job": "my-pipeline", "build": 142}

# Wait for processing to complete (check logs or /ready endpoint)

# Step 3: Run AI diagnosis
curl -X POST http://localhost:8000/api/v1/diagnosis/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name": "my-pipeline", "build_number": 142}'
```

**AI Diagnosis Engine internal steps:**

```
1. Retrieve all log chunks for build #142 from PostgreSQL
   - Sort by severity (FATAL > ERROR > WARNING > INFO)
   - Take top 200 chunks
   |
2. Build search query from error lines in top 5 chunks
   - Extract lines containing ERROR, FATAL, FAILED, EXCEPTION
   |
3. Generate embedding for search query
   |
4. Vector similarity search over historical_incidents in PostgreSQL
   - Returns 5 most similar past failures with resolutions
   |
5. Search knowledge base (keyword match)
   - Searches maven.md, docker.md, kubernetes.md, general.md
   - Returns top 3 relevant KB entries
   |
6. Build RAG prompt with:
   - Build info (job, number, status, branch, duration)
   - Top 10 error log chunks (max 2000 chars each)
   - Historical incidents
   - Knowledge base context
   |
7. Call LLM (Claude / GPT / local)
   - System prompt: "You are a senior DevOps engineer..."
   - Returns structured JSON with root_cause, explanation,
     suggested_fix, confidence, error_category
   |
8. Parse LLM response into DiagnosisResult
```

**Example response:**

```json
{
  "id": "a1b2c3d4-...",
  "job_name": "my-pipeline",
  "build_number": 142,
  "root_cause": "Docker base image 'node:16-alpine' no longer exists in registry",
  "explanation": "The build failed during the Docker build stage because the specified base image node:16-alpine has been removed from Docker Hub. Node 16 reached end-of-life in September 2023 and its images were subsequently deprecated.",
  "suggested_fix": "1. Update Dockerfile FROM to use node:18-alpine or node:20-alpine\n2. Pin to a specific digest for stability\n3. Consider using your organization's internal base image registry",
  "confidence": "HIGH",
  "error_category": "docker",
  "relevant_log_chunks": ["chunk-id-1", "chunk-id-2"],
  "timestamp": "2026-03-06T12:00:00Z"
}
```

### Flow 3: Multi-Agent Analysis

```bash
curl -X POST http://localhost:8000/api/v1/diagnosis/analyze/agents \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name": "my-pipeline", "build_number": 142}'
```

**LangGraph execution:**

```
                    Entry
                      |
                      v
              +-------+-------+
              | Log Analysis  |  "Primary error: Docker build failed at line 847"
              | Agent         |
              +-------+-------+
                      |
                      v
              +-------+-------+
              | Infrastructure|  "Docker daemon accessible, no network issues"
              | Agent         |
              +-------+-------+
                      |
                      v
              +-------+-------+
              | Dependency    |  "No dependency issues detected"
              | Agent         |
              +-------+-------+
                      |
                      v
              +-------+-------+
              | Test Failure  |  "No test failures detected"
              | Agent         |
              +-------+-------+
                      |
                      v
              +-------+-------+
              | Build Error   |  "No compilation errors detected"
              | Agent         |
              +-------+-------+
                      |
                      v
              +-------+-------+
              | Synthesizer   |  Combines all agent outputs into final diagnosis
              +-------+-------+
                      |
                      v
                   Result
```

### Flow 4: Conversational Debugging

```bash
# Start a chat session
curl -X POST http://localhost:8000/api/v1/chat/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Why did build #142 fail?",
    "job_name": "my-pipeline",
    "build_number": 142
  }'

# Follow-up in same session
curl -X POST http://localhost:8000/api/v1/chat/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What base image should I use instead?",
    "job_name": "my-pipeline",
    "build_number": 142,
    "session_id": "returned-session-id"
  }'
```

### Flow 5: CLI Workflow

```bash
# Authenticate
aiops login --username admin

# List recent failures
aiops failures my-pipeline --limit 5

# Trigger collection + diagnosis
aiops collect my-pipeline 142
aiops diagnose my-pipeline 142

# Interactive debugging
aiops chat --job-name my-pipeline --build-number 142
> Why did it fail?
> AI: The failure occurred during the Docker build stage...
> What's the fix?
> AI: Update your Dockerfile base image from node:16 to node:18...
> quit

# Search historical failures
aiops search "Docker image not found"
```

---

## Full Local Testing Walkthrough

This is a complete step-by-step test of the entire system using the local Jenkins instance. No external services needed (except a Hugging Face API token for the LLM).

### Step 0: Start everything

```bash
# Terminal 1 -- infrastructure + Jenkins
cp .env.example .env
# Edit .env: set HUGGINGFACE_API_TOKEN=hf_your-token

docker-compose up -d jenkins postgres minio kafka redis

# Wait for Jenkins to become healthy (~2 min on first run)
echo "Waiting for Jenkins..."
until curl -sf http://localhost:8080/login > /dev/null 2>&1; do sleep 5; done
echo "Jenkins is ready."
```

### Step 1: Trigger failing builds in Jenkins

```bash
# Trigger all 4 failure demo jobs using the Jenkins API
curl -X POST "http://localhost:8080/job/demo-failure-maven/build" --user admin:admin
curl -X POST "http://localhost:8080/job/demo-failure-docker/build" --user admin:admin
curl -X POST "http://localhost:8080/job/demo-failure-tests/build" --user admin:admin
curl -X POST "http://localhost:8080/job/demo-failure-k8s/build" --user admin:admin

# Also trigger a success build for comparison
curl -X POST "http://localhost:8080/job/demo-success/build" --user admin:admin
```

Wait ~10 seconds for all builds to complete. Verify:

```bash
# Check build results
curl -s "http://localhost:8080/job/demo-failure-maven/1/api/json" --user admin:admin | python3 -c "import sys,json; print(json.load(sys.stdin)['result'])"
# Expected: FAILURE

curl -s "http://localhost:8080/job/demo-success/1/api/json" --user admin:admin | python3 -c "import sys,json; print(json.load(sys.stdin)['result'])"
# Expected: SUCCESS
```

### Step 2: Verify Jenkins logs are accessible

```bash
# Fetch raw console log for the Maven failure
curl -s "http://localhost:8080/job/demo-failure-maven/1/consoleText" --user admin:admin
# You should see: [ERROR] Could not resolve dependencies...
```

### Step 3: Start the AIOps API

```bash
# Terminal 2 -- activate venv and start API
source .venv/bin/activate
uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```

Verify:

```bash
curl -s http://localhost:8000/health | python3 -m json.tool
# {"status": "healthy", "version": "1.0.0", "components": {}}

curl -s http://localhost:8000/ready | python3 -m json.tool
# {"ready": true, "checks": {"postgres": "ok"}}
```

### Step 4: Get an API token

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "changeme"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

echo $TOKEN
# Should print a JWT string
```

### Step 5: Collect logs from Jenkins

```bash
# Collect the Maven failure build log
curl -s -X POST http://localhost:8000/api/v1/builds/demo-failure-maven/1/collect \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
# {"status": "queued", "job": "demo-failure-maven", "build": 1}

# Collect the Docker failure
curl -s -X POST http://localhost:8000/api/v1/builds/demo-failure-docker/1/collect \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool

# Collect the test failure
curl -s -X POST http://localhost:8000/api/v1/builds/demo-failure-tests/1/collect \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool

# Collect the K8s failure
curl -s -X POST http://localhost:8000/api/v1/builds/demo-failure-k8s/1/collect \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
```

Wait ~5 seconds for log processing (chunking + embedding).

### Step 6: Verify chunks are stored

```bash
# Check that log chunks were created in PostgreSQL
curl -s "http://localhost:8000/api/v1/builds/demo-failure-maven/1/chunks?limit=5" \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
# Should return chunks with chunk_text containing Maven error messages
```

### Step 7: Run AI diagnosis

```bash
# Diagnose the Maven failure
curl -s -X POST http://localhost:8000/api/v1/diagnosis/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name": "demo-failure-maven", "build_number": 1}' | python3 -m json.tool
```

**Expected output (example):**
```json
{
  "root_cause": "Maven dependency com.example:missing-lib:1.0 not found in central repository",
  "explanation": "The build failed because Maven could not resolve the dependency...",
  "suggested_fix": "1. Verify the artifact exists in your repository\n2. Check the version...",
  "confidence": "HIGH",
  "error_category": "dependency"
}
```

```bash
# Diagnose the Docker failure
curl -s -X POST http://localhost:8000/api/v1/diagnosis/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name": "demo-failure-docker", "build_number": 1}' | python3 -m json.tool

# Diagnose the test failure
curl -s -X POST http://localhost:8000/api/v1/diagnosis/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name": "demo-failure-tests", "build_number": 1}' | python3 -m json.tool

# Diagnose the K8s failure
curl -s -X POST http://localhost:8000/api/v1/diagnosis/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name": "demo-failure-k8s", "build_number": 1}' | python3 -m json.tool
```

### Step 8: Run multi-agent analysis

```bash
curl -s -X POST http://localhost:8000/api/v1/diagnosis/analyze/agents \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name": "demo-failure-tests", "build_number": 1}' | python3 -m json.tool
# Returns per-agent analysis + synthesized final diagnosis
```

### Step 9: Test conversational debugging

```bash
curl -s -X POST http://localhost:8000/api/v1/chat/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Why did the demo-failure-docker build fail?",
    "job_name": "demo-failure-docker",
    "build_number": 1
  }' | python3 -m json.tool
# AI responds with context-aware explanation about the missing Docker image
```

### Step 10: Store a resolved incident (self-learning)

```bash
curl -s -X POST http://localhost:8000/api/v1/diagnosis/incidents \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "job_name": "demo-failure-docker",
    "build_number": 1,
    "error_category": "docker",
    "root_cause": "Docker base image node:16-alpine deprecated and removed",
    "resolution": "Updated Dockerfile FROM node:16-alpine to node:20-alpine",
    "resolved_by": "developer@example.com",
    "approved": true,
    "tags": ["docker", "base-image", "node"]
  }' | python3 -m json.tool
```

### Step 11: Search historical incidents

```bash
# Future Docker image failures will find this incident
curl -s "http://localhost:8000/api/v1/diagnosis/search?query=docker+image+not+found&limit=3" \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
# Should return the incident you just stored
```

### Step 12: Test the CLI

```bash
aiops login --username admin
# Enter password: changeme

aiops failures demo-failure-maven --limit 5
aiops diagnose demo-failure-maven 1
aiops chat --job-name demo-failure-tests --build-number 1
aiops search "NullPointerException"
```

### Step 13: Check Prometheus metrics

```bash
curl -s http://localhost:8000/metrics | grep aiops_
# Should show:
#   aiops_logs_collected_total
#   aiops_diagnosis_total
#   aiops_embedding_latency_seconds
#   aiops_vector_search_latency_seconds
#   etc.
```

### Step 14: Run unit tests

```bash
pytest -v
# Expected: 8 tests pass (chunking, jenkins patterns, diagnosis parsing)

pytest --cov=src --cov-report=term-missing
```

### Cleanup

```bash
docker-compose down -v   # Stop all services and remove volumes
```

---

## API Reference

All endpoints (except health, auth, and webhooks) require `Authorization: Bearer <token>`.

### Authentication

| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/token` | Get JWT token. Body: `{"username": "...", "password": "..."}` |

### Health

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Liveness probe |
| GET | `/ready` | Readiness probe (checks PostgreSQL connectivity) |
| GET | `/metrics` | Prometheus metrics |

### Webhooks

| Method | Endpoint | Description |
|---|---|---|
| POST | `/webhooks/jenkins` | Jenkins build notification webhook |

### Builds

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/builds/ingested` | List all builds stored in PostgreSQL (for UI dropdowns) |
| GET | `/api/v1/builds/{job}/failures` | List recent failed builds from Jenkins |
| GET | `/api/v1/builds/{job}/{build}` | Get build details from Jenkins |
| POST | `/api/v1/builds/{job}/{build}/collect` | Trigger log collection and ingestion |
| GET | `/api/v1/builds/{job}/{build}/chunks` | Get processed log chunks from PostgreSQL |

### Diagnosis

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/v1/diagnosis/analyze` | Run RAG diagnosis |
| POST | `/api/v1/diagnosis/analyze/agents` | Run multi-agent analysis |
| POST | `/api/v1/diagnosis/incidents` | Store resolved incident (requires `write` scope) |
| GET | `/api/v1/diagnosis/search?query=...` | Search similar historical failures |

### Chat

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/v1/chat/` | Send message to debugging chat |
| DELETE | `/api/v1/chat/{session_id}` | Clear chat session |

---

## CLI Reference

```
Usage: aiops [OPTIONS] COMMAND [ARGS]

Commands:
  login      Authenticate with the AIOps API
  diagnose   Run AI diagnosis on a failed build
  failures   List recent failed builds
  collect    Trigger log collection for a build
  chat       Interactive debugging chat
  search     Search for similar historical failures
```

| Command | Example | Description |
|---|---|---|
| `login` | `aiops login --username admin` | Authenticate (prompts for password) |
| `diagnose` | `aiops diagnose my-job 42` | Run AI root-cause analysis |
| `failures` | `aiops failures my-job --limit 10` | List recent failures |
| `collect` | `aiops collect my-job 42` | Queue log collection |
| `chat` | `aiops chat --job-name my-job --build-number 42` | Interactive debugging |
| `search` | `aiops search "npm install failed"` | Search historical incidents |

---

## Streamlit Chat UI

A browser-based chat interface is included and runs as a Docker service on port 8501.

### Access

```
http://localhost:8501
Login: admin / changeme
```

### Features

| Feature | Description |
|---|---|
| **Login** | JWT auth via the API — no separate credentials needed |
| **Build picker** | Sidebar dropdown auto-populated from `GET /api/v1/builds/ingested` — only shows builds that have been collected and processed |
| **Chat** | RAG-powered conversation — responses use log chunks from the selected build as context |
| **Persistent sessions** | Chat history is stored in PostgreSQL, survives container restarts |
| **New chat** | Button to clear session and start fresh |

### Usage flow

1. Open `http://localhost:8501`
2. Sign in
3. Pick a build from the sidebar dropdown (or type job/build manually if no builds are ingested yet)
4. Ask questions: *"What caused this failure?"*, *"How do I fix the dependency issue?"*, *"Which stage failed first?"*

### Start/stop

```bash
# Start (included in docker compose up)
docker compose up -d streamlit

# Rebuild after UI changes
docker compose build streamlit && docker compose up -d --force-recreate streamlit

# Logs
docker compose logs streamlit -f
```

---

## AI / RAG Pipeline

The diagnosis engine (`src/ai/engine.py`) implements a 6-step Retrieval-Augmented Generation pipeline:

```
Step 1: Retrieve Error Chunks
    |  SQL query: SELECT * FROM log_chunks WHERE job_name=$1 AND build_number=$2
    |  Sort by severity (FATAL > ERROR > WARNING > INFO)
    |  Limit: 200 chunks, use top 10 for LLM context
    v
Step 2: Build Search Query
    |  Extract ERROR/FATAL/EXCEPTION lines from top 5 chunks
    |  Concatenate into a natural language query
    v
Step 3: Embed Query + Search Historical Incidents
    |  Generate 384-dim embedding of query
    |  Cosine similarity search in historical_incidents collection
    |  Returns 5 most similar past failures with resolutions
    v
Step 4: Search Knowledge Base
    |  Keyword search across knowledge_base/*.md files
    |  Returns top 3 matching KB entries
    v
Step 5: LLM Inference
    |  Build prompt with: build info + log chunks + history + KB
    |  System: "You are a senior DevOps engineer..."
    |  Model: Claude / GPT-4 / local LLM (configurable)
    |  Output: structured JSON
    v
Step 6: Parse Response
    |  Extract JSON from markdown code block
    |  Map to DiagnosisResult Pydantic model
    |  Record confidence metrics
    v
  DiagnosisResult
    - root_cause: str
    - explanation: str
    - suggested_fix: str
    - confidence: HIGH | MEDIUM | LOW
    - error_category: str
```

### LLM Provider Configuration

```env
# Hugging Face (default -- free tier available)
LLM_PROVIDER=huggingface
HUGGINGFACE_API_TOKEN=hf_...
LLM_MODEL=mistralai/Mistral-7B-Instruct-v0.3
# Any HF text-generation model works: meta-llama/Meta-Llama-3.1-8B-Instruct, etc.
# Optional: point to a dedicated Inference Endpoint
# HUGGINGFACE_MODEL_URL=https://xyz.us-east-1.aws.endpoints.huggingface.cloud

# Anthropic
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
LLM_MODEL=claude-sonnet-4-20250514

# OpenAI
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4o

# Local (Ollama)
LLM_PROVIDER=local
LLM_MODEL=llama3.1:70b
# Requires Ollama running at localhost:11434
```

---

## Multi-Agent System

Implemented in `src/ai/agents.py` using LangGraph StateGraph.

Five specialized agents analyze the failure in sequence, then a synthesizer combines their findings:

| Agent | Focus Area | Detects |
|---|---|---|
| **Log Analysis** | Primary error identification | Root error, failure point, stack traces, pipeline stage |
| **Infrastructure** | System-level issues | Docker failures, K8s issues, network, resource constraints |
| **Dependency** | Package management | Maven/npm/pip failures, version conflicts, missing packages |
| **Test Failure** | Test analysis | Unit/integration failures, flaky tests, assertion errors |
| **Build Error** | Compilation | Compiler errors, syntax errors, type errors, missing imports |
| **Synthesizer** | Combines all analyses | Final diagnosis, error category, primary responsible agent |

---

## Log Chunking Strategy

The chunking engine (`src/chunking/engine.py`) uses context-aware splitting:

| Feature | Implementation |
|---|---|
| **Window size** | 150 lines per chunk (configurable) |
| **Overlap** | 10 lines between consecutive chunks |
| **Stage detection** | Regex patterns for `[Pipeline] { (StageName) }`, `Stage "..."`, etc. |
| **Stack trace preservation** | Never splits mid-stack-trace; detects `Traceback`, `at ...`, `Caused by:` |
| **Severity detection** | FATAL > ERROR > WARNING > INFO based on keyword regex |
| **Stage boundary flush** | Emits current chunk when a new stage is detected |

Each chunk contains:

```json
{
  "id": "uuid",
  "job_name": "my-pipeline",
  "build_number": 142,
  "stage": "Build",
  "timestamp": "2026-03-06T12:00:00Z",
  "chunk_text": "... 150 lines of log ...",
  "line_start": 847,
  "line_end": 996,
  "severity": "ERROR",
  "stacktrace": "java.lang.NullPointerException\n    at ..."
}
```

---

## PostgreSQL + pgvector Schema

All data lives in a single PostgreSQL database (`aiops`) with the `vector` extension enabled. Five tables cover every concern — no separate vector DB needed.

### Table: `log_chunks`

| Column | Type | Indexed | Description |
|---|---|---|---|
| `id` | UUID | PK | Chunk identifier |
| `job_name` | VARCHAR | B-tree | Jenkins job name |
| `build_number` | INTEGER | B-tree | Build number |
| `stage` | VARCHAR | — | Pipeline stage name |
| `severity` | VARCHAR | B-tree | FATAL / ERROR / WARNING / INFO |
| `line_start` | INTEGER | — | First line number in original log |
| `line_end` | INTEGER | — | Last line number |
| `chunk_text` | TEXT | — | Raw log text (up to 150 lines) |
| `stacktrace` | TEXT | — | Extracted stack trace |
| `embedding` | vector(384) | HNSW cosine | MiniLM-L6-v2 embedding |
| `created_at` | TIMESTAMPTZ | — | Ingestion timestamp |

### Table: `historical_incidents`

| Column | Type | Indexed | Description |
|---|---|---|---|
| `id` | UUID | PK | Incident identifier |
| `job_name` | VARCHAR | B-tree | Source job |
| `build_number` | INTEGER | — | Source build |
| `error_category` | VARCHAR | B-tree | compilation / docker / k8s / etc. |
| `root_cause` | TEXT | — | Root cause description |
| `resolution` | TEXT | — | How it was fixed |
| `resolved_by` | VARCHAR | — | Engineer who resolved |
| `approved` | BOOLEAN | — | Peer-reviewed flag |
| `tags` | JSONB | — | Labels for categorization |
| `embedding` | vector(384) | HNSW cosine | Incident description embedding |
| `created_at` | TIMESTAMPTZ | — | Storage timestamp |

### Table: `builds`

| Column | Type | Indexed | Description |
|---|---|---|---|
| `id` | UUID | PK | Row identifier |
| `job_name` | VARCHAR | Unique (job+build) | Jenkins job name |
| `build_number` | INTEGER | Unique (job+build) | Build number |
| `status` | VARCHAR | — | FAILURE / SUCCESS / etc. |
| `branch` | VARCHAR | — | Git branch |
| `total_chunks` | INTEGER | — | Number of log chunks ingested |
| `collected_at` | TIMESTAMPTZ | — | When logs were collected |

### Table: `diagnosis_results`

| Column | Type | Description |
|---|---|---|
| `id` | UUID | Diagnosis identifier |
| `job_name` | VARCHAR | Source job |
| `build_number` | INTEGER | Source build |
| `root_cause` | TEXT | AI-identified root cause |
| `explanation` | TEXT | Detailed explanation |
| `suggested_fix` | TEXT | Recommended remediation |
| `confidence` | VARCHAR | HIGH / MEDIUM / LOW |
| `error_category` | VARCHAR | Failure type |
| `relevant_log_chunks` | JSONB | List of contributing chunk IDs |
| `created_at` | TIMESTAMPTZ | Analysis timestamp |

### Table: `chat_sessions`

| Column | Type | Description |
|---|---|---|
| `session_id` | VARCHAR | Session identifier (PK) |
| `messages` | JSONB | Full conversation history (last 20 messages) |
| `created_at` | TIMESTAMPTZ | Session start |
| `updated_at` | TIMESTAMPTZ | Last message timestamp |

### Vector search queries

```sql
-- Find similar log chunks (cosine similarity)
SELECT id, chunk_text, job_name, build_number,
       1 - (embedding <=> $1) AS score
FROM log_chunks
WHERE job_name = $2
ORDER BY embedding <=> $1
LIMIT 10;

-- Find similar historical incidents
SELECT root_cause, resolution, error_category,
       1 - (embedding <=> $1) AS score
FROM historical_incidents
ORDER BY embedding <=> $1
LIMIT 5;
```

---

## Self-Learning System

The system improves over time by storing approved resolutions:

```
1. AI generates diagnosis for new failure
   |
2. Engineer reviews diagnosis
   |
3. Engineer approves or corrects the resolution
   |
   POST /api/v1/diagnosis/incidents
   {
     "job_name": "my-pipeline",
     "build_number": 142,
     "error_category": "docker",
     "root_cause": "Base image deprecated",
     "resolution": "Updated Dockerfile FROM node:16 to node:20",
     "resolved_by": "jane@example.com",
     "approved": true,
     "tags": ["docker", "base-image", "deprecation"]
   }
   |
4. Resolution embedded and stored in historical_incidents
   |
5. Future similar failures retrieve this incident via semantic search
   - Improves LLM context with proven solutions
   - Increases diagnosis confidence over time
```

---

## Testing

### Run all tests

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Run with coverage
pytest --cov=src --cov-report=term-missing

# Run specific test file
pytest tests/test_chunking.py -v

# Run specific test
pytest tests/test_chunking.py::test_stacktrace_detection -v
```

### Test Descriptions

#### `tests/test_chunking.py` — Chunking Engine Tests

| Test | Validates |
|---|---|
| `test_basic_chunking` | Lines are chunked and fields populated correctly |
| `test_stage_detection` | Pipeline stage markers (`[Pipeline] { (Build) }`) are detected |
| `test_error_severity_detection` | Chunks with ERROR lines get `severity=ERROR` |
| `test_stacktrace_detection` | Java/Python stack traces are preserved in `stacktrace` field |
| `test_empty_input` | Empty input returns no chunks |
| `test_large_chunk_splitting` | 100 lines with `chunk_size=10` produces 5+ chunks |

#### `tests/test_jenkins.py` — Error Pattern Tests

| Test | Validates |
|---|---|
| `test_error_patterns_compilation` | Each of 8 error categories matches its example string |
| `test_all_categories_present` | All expected categories exist in `ERROR_PATTERNS` |

#### `tests/test_diagnosis.py` — Diagnosis Parsing Tests

| Test | Validates |
|---|---|
| `test_parse_valid_json_response` | LLM JSON in code block is parsed correctly |
| `test_parse_malformed_response` | Non-JSON LLM response falls back gracefully |
| `test_parse_json_without_code_block` | Raw JSON (no markdown wrapper) is parsed |

### Integration Test (manual, requires running services)

```bash
# 1. Start infrastructure
docker-compose up -d postgres minio kafka redis

# 2. Start API
uvicorn src.api.main:app --port 8000 &

# 3. Get token
TOKEN=$(curl -s -X POST http://localhost:8000/auth/token \
  -d '{"username":"admin","password":"changeme"}' \
  -H "Content-Type: application/json" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 4. Health check
curl -s http://localhost:8000/health | python3 -m json.tool
# Expected: {"status": "healthy", "version": "1.0.0", ...}

# 5. Readiness check
curl -s http://localhost:8000/ready | python3 -m json.tool
# Expected: {"ready": true, "checks": {"postgres": "ok"}}

# 6. Trigger log collection (requires Jenkins access)
curl -s -X POST http://localhost:8000/api/v1/builds/my-job/1/collect \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool

# 7. Run diagnosis (requires processed logs)
curl -s -X POST http://localhost:8000/api/v1/diagnosis/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"job_name":"my-job","build_number":1}' | python3 -m json.tool

# 8. Chat
curl -s -X POST http://localhost:8000/api/v1/chat/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message":"Why did build 1 fail?","job_name":"my-job","build_number":1}' \
  | python3 -m json.tool

# 9. Check Prometheus metrics
curl -s http://localhost:8000/metrics | grep aiops_
```

### Load Test (optional)

```bash
# Install locust
pip install locust

# Create locustfile.py and run against the API
# Validates: concurrent diagnosis requests, embedding throughput, vector search latency
```

---

## Kubernetes Deployment

### Using raw manifests

```bash
# Create namespace
kubectl apply -f k8s/namespace.yaml

# Deploy secrets (edit first!)
# IMPORTANT: Update k8s/secrets/secrets.yaml with real values
kubectl apply -f k8s/secrets/secrets.yaml

# Deploy config
kubectl apply -f k8s/configmaps/config.yaml

# Deploy PostgreSQL with pgvector
kubectl apply -f k8s/deployments/postgres.yaml

# Deploy application services
kubectl apply -f k8s/deployments/api-gateway.yaml
kubectl apply -f k8s/deployments/log-collector.yaml
kubectl apply -f k8s/deployments/log-processor.yaml
kubectl apply -f k8s/deployments/embedding-service.yaml
kubectl apply -f k8s/deployments/ai-engine.yaml

# Deploy services and ingress
kubectl apply -f k8s/services/services.yaml

# Deploy autoscaling
kubectl apply -f k8s/hpa/autoscaling.yaml

# Verify
kubectl get pods -n aiops
kubectl get hpa -n aiops
```

### Key Kubernetes features

- **3 API replicas** with topology spread across nodes
- **HPA autoscaling**: API (2-10), log processor (2-20), embedding worker (1-10)
- **PostgreSQL StatefulSet** with pgvector and 50Gi persistent volume
- **Security**: non-root, read-only filesystem, no privilege escalation
- **Health probes**: liveness (`/health`), readiness (`/ready`)
- **Prometheus annotations** for automatic metrics scraping
- **Ingress** with TLS via cert-manager

---

## Helm Deployment

```bash
# Install with custom values
helm install aiops ./helm/aiops \
  --namespace aiops \
  --create-namespace \
  --set secrets.huggingfaceApiToken="hf_your-token" \
  --set secrets.jenkinsUrl="https://jenkins.example.com" \
  --set secrets.jenkinsUsername="admin" \
  --set secrets.jenkinsApiToken="your-token" \
  --set secrets.apiSecretKey="$(openssl rand -hex 32)" \
  --set config.llmProvider="huggingface" \
  --set config.llmModel="mistralai/Mistral-7B-Instruct-v0.3"

# Upgrade
helm upgrade aiops ./helm/aiops -n aiops --reuse-values \
  --set replicaCount.api=5

# Custom values file
helm install aiops ./helm/aiops -n aiops -f my-values.yaml

# Uninstall
helm uninstall aiops -n aiops
```

### Configurable Helm values

| Key | Default | Description |
|---|---|---|
| `replicaCount.api` | 3 | API server replicas |
| `replicaCount.logProcessor` | 3 | Log processor workers |
| `replicaCount.embeddingWorker` | 2 | Embedding generation workers |
| `config.llmProvider` | anthropic | LLM provider: anthropic / openai / local |
| `config.llmModel` | claude-sonnet-4-20250514 | LLM model ID |
| `autoscaling.api.maxReplicas` | 10 | Max API pods |
| `autoscaling.logProcessor.maxReplicas` | 20 | Max processor pods |
| `postgres.persistence.size` | 50Gi | PostgreSQL storage size |

---

## Observability

### Prometheus Metrics (15 metrics)

Exposed at `GET /metrics`:

| Metric | Type | Description |
|---|---|---|
| `aiops_logs_collected_total` | Counter | Total logs collected from Jenkins |
| `aiops_log_collection_duration_seconds` | Histogram | Log collection time (p50, p95, p99) |
| `aiops_log_collection_errors_total` | Counter | Collection failures |
| `aiops_chunks_generated_total` | Counter | Log chunks created |
| `aiops_log_processing_duration_seconds` | Histogram | Full pipeline processing time |
| `aiops_embeddings_generated_total` | Counter | Embeddings generated |
| `aiops_embedding_latency_seconds` | Histogram | Embedding batch latency |
| `aiops_vector_search_latency_seconds` | Histogram | pgvector search latency |
| `aiops_diagnosis_total` | Counter | Diagnoses by confidence level |
| `aiops_diagnosis_latency_seconds` | Histogram | AI diagnosis latency |
| `aiops_active_diagnoses` | Gauge | In-progress diagnoses |
| `aiops_api_requests_total` | Counter | API requests by method/endpoint/status |
| `aiops_api_latency_seconds` | Histogram | API response latency |
| `aiops_system_info` | Info | Version and provider metadata |

### Grafana Dashboard

Pre-built dashboard at `grafana/dashboards/aiops.json` with 11 panels:

- Logs Collected (stat)
- Diagnoses Performed (stat)
- Active Diagnoses (gauge)
- Collection Errors (stat with threshold coloring)
- Log Collection Duration (p50/p95/p99 timeseries)
- AI Diagnosis Latency (p50/p95 timeseries)
- Embedding Generation Latency (p50/p95 timeseries)
- Vector Search Latency (p50/p95 timeseries)
- Diagnosis by Confidence (pie chart)
- API Request Rate (timeseries)
- Chunks and Embeddings Generated (timeseries)

Import: Grafana > Dashboards > Import > upload `grafana/dashboards/aiops.json`

### OpenTelemetry Tracing

Distributed tracing via OTLP gRPC exporter. Configure:

```env
OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4317
```

### Structured Logging

All logs are structured JSON via `structlog`:

```json
{
  "event": "diagnosis_complete",
  "job": "my-pipeline",
  "build": 142,
  "confidence": "HIGH",
  "category": "docker",
  "elapsed": "3.42s",
  "request_id": "a1b2c3d4"
}
```

---

## Security

| Feature | Implementation |
|---|---|
| **Authentication** | JWT tokens via `/auth/token` (HS256) |
| **Authorization** | RBAC with scopes: `read`, `write`, `admin` |
| **Webhook verification** | HMAC-SHA256 signature validation |
| **Password storage** | bcrypt hashing via passlib |
| **Secrets management** | Kubernetes Secrets (base64) or env vars |
| **Container security** | Non-root user, read-only filesystem, no privilege escalation |
| **Network** | TLS via Ingress + cert-manager |
| **API security** | CORS whitelist, rate limiting (via Ingress annotation) |
| **Credential encryption** | Jenkins API tokens stored in K8s Secrets, never logged |

### Scope-based access

| Scope | Permissions |
|---|---|
| `read` | View builds, chunks, diagnosis results, search |
| `write` | Above + store incidents, trigger collection |
| `admin` | Above + manage users, system config |

---

## Scalability

### Design for 1000+ pipelines and 10GB+ logs

| Challenge | Solution |
|---|---|
| **Large logs (10GB+)** | Streaming download from Jenkins, 10MB flush intervals to MinIO, never loads full file into memory |
| **High throughput** | Kafka message queue decouples ingestion from processing; workers scale independently |
| **Concurrent pipelines** | Horizontal pod autoscaling: processors scale to 20 replicas at 75% CPU |
| **Embedding bottleneck** | Dedicated embedding workers with batch processing (64 chunks/batch), thread pool execution |
| **Vector DB scale** | pgvector with HNSW indexes, SQL-filtered cosine search, batch upsert |
| **Multiple Jenkins** | `MultiJenkinsClient` manages connections to N instances with independent auth |
| **API throughput** | 3+ API replicas behind load balancer, HPA scales to 10 at 70% CPU |

### Capacity estimates

| Metric | Capacity |
|---|---|
| Log ingestion | ~100MB/s per collector (streaming) |
| Chunking | ~50,000 lines/s per processor |
| Embedding generation | ~500 chunks/s per worker (CPU) |
| Vector search | <50ms p95 (filtered, indexed) |
| AI diagnosis | 5-30s per build (depends on LLM) |
| Concurrent diagnoses | Limited by LLM API rate limits |

---

## Configuration Reference

All configuration is via environment variables. See `.env.example` for the complete list.

| Variable | Default | Description |
|---|---|---|
| `JENKINS_URL` | `http://localhost:8080` | Jenkins base URL |
| `JENKINS_USERNAME` | `admin` | Jenkins API username |
| `JENKINS_API_TOKEN` | `` | Jenkins API token |
| `JENKINS_WEBHOOK_SECRET` | `` | HMAC secret for webhook verification |
| `LLM_PROVIDER` | `anthropic` | LLM provider: `huggingface`, `anthropic`, `openai`, `local` |
| `HUGGINGFACE_API_TOKEN` | `` | Hugging Face API token |
| `HUGGINGFACE_MODEL_URL` | `` | Optional: custom HF Inference Endpoint URL |
| `ANTHROPIC_API_KEY` | `` | Anthropic API key |
| `OPENAI_API_KEY` | `` | OpenAI API key |
| `LLM_MODEL` | `claude-sonnet-4-20250514` | LLM model identifier |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Embedding model |
| `DATABASE_URL` | `postgresql+asyncpg://aiops:aiops@localhost:5432/aiops` | PostgreSQL + pgvector connection DSN |
| `MINIO_ENDPOINT` | `localhost:9000` | MinIO endpoint |
| `MINIO_ACCESS_KEY` | `minioadmin` | MinIO access key |
| `MINIO_SECRET_KEY` | `minioadmin` | MinIO secret key |
| `MINIO_BUCKET` | `aiops-logs` | MinIO bucket for logs |
| `KAFKA_BOOTSTRAP_SERVERS` | `localhost:9092` | Kafka broker addresses |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `API_SECRET_KEY` | `change-this-in-production` | JWT signing secret |
| `API_PORT` | `8000` | API server port |
| `LOG_LEVEL` | `INFO` | Application log level |

---

## Troubleshooting

### PostgreSQL connection failed on startup

```
WARNING: pgvector_init_failed
```

PostgreSQL is not running or not reachable. The API starts anyway and retries on first request.

```bash
docker-compose up -d postgres
psql postgresql://aiops:aiops@localhost:5432/aiops
```

### MinIO bucket creation failed

```
WARNING: minio_init_failed
```

```bash
docker-compose up -d minio
# Console: http://localhost:9001 (minioadmin / minioadmin)
```

### Embedding model download slow on first run

The `all-MiniLM-L6-v2` model (~80MB) downloads on first use. Pre-download:

```bash
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"
```

### Jenkins API returns 403

Verify credentials:

```bash
curl -u admin:your-token https://jenkins.example.com/api/json
```

Ensure the user has `Overall/Read` and `Job/Read` permissions.

### LLM API rate limited

The system will retry (via tenacity) but may fail on high load. Solutions:
- Increase API rate limits with your provider
- Use `LLM_PROVIDER=local` with Ollama for unlimited local inference
- Scale down concurrent diagnosis requests

---

## Future Roadmap

| Phase | Feature | Description |
|---|---|---|
| **v1.1** | Slack / Teams bot | Real-time failure notifications with diagnosis |
| **v1.1** | React dashboard | Visual failure analytics, MTTR tracking, team views |
| **v1.2** | Predictive failure detection | ML model trained on historical patterns to predict failures before completion |
| **v1.2** | Flaky test detection | Statistical analysis of test pass/fail rates across builds |
| **v1.3** | Failure clustering | Group similar failures using embedding cosine similarity |
| **v1.3** | Auto-remediation | Trigger Jenkins rebuild with corrected parameters for known patterns |
| **v2.0** | Multi-LLM routing | Fast models for triage (Haiku), powerful models for deep analysis (Opus) |
| **v2.0** | Fine-tuned embeddings | Train on organization-specific log patterns for better retrieval |
| **v2.1** | GitOps integration | ArgoCD-based deployment with automatic rollback on failure detection |
| **v2.1** | Multi-tenant support | Isolated teams with separate RBAC, quotas, and vector namespaces |
