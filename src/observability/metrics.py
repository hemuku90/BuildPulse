"""Prometheus metrics for system observability."""

from prometheus_client import Counter, Histogram, Gauge, Info

# --- Log Collection ---
LOGS_COLLECTED_TOTAL = Counter(
    "aiops_logs_collected_total",
    "Total number of logs collected from Jenkins",
)
LOG_COLLECTION_DURATION = Histogram(
    "aiops_log_collection_duration_seconds",
    "Time to collect a single build log",
    buckets=[1, 5, 10, 30, 60, 120, 300, 600],
)
LOG_COLLECTION_ERRORS = Counter(
    "aiops_log_collection_errors_total",
    "Total log collection errors",
)

# --- Log Processing ---
CHUNKS_GENERATED_TOTAL = Counter(
    "aiops_chunks_generated_total",
    "Total log chunks generated",
)
LOG_PROCESSING_DURATION = Histogram(
    "aiops_log_processing_duration_seconds",
    "Time to process a complete log",
    buckets=[1, 5, 10, 30, 60, 120, 300],
)

# --- Embeddings ---
EMBEDDINGS_GENERATED_TOTAL = Counter(
    "aiops_embeddings_generated_total",
    "Total embeddings generated",
)
EMBEDDING_LATENCY = Histogram(
    "aiops_embedding_latency_seconds",
    "Embedding generation latency per batch",
    buckets=[0.1, 0.5, 1, 2, 5, 10],
)

# --- Vector Search ---
VECTOR_SEARCH_LATENCY = Histogram(
    "aiops_vector_search_latency_seconds",
    "Vector search latency",
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2],
)

# --- AI Diagnosis ---
DIAGNOSIS_TOTAL = Counter(
    "aiops_diagnosis_total",
    "Total diagnoses performed",
    ["confidence"],
)
DIAGNOSIS_LATENCY = Histogram(
    "aiops_diagnosis_latency_seconds",
    "AI diagnosis latency",
    buckets=[1, 5, 10, 30, 60],
)
ACTIVE_DIAGNOSES = Gauge(
    "aiops_active_diagnoses",
    "Number of diagnoses currently in progress",
)

# --- API ---
API_REQUESTS_TOTAL = Counter(
    "aiops_api_requests_total",
    "Total API requests",
    ["method", "endpoint", "status"],
)
API_LATENCY = Histogram(
    "aiops_api_latency_seconds",
    "API request latency",
    ["method", "endpoint"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 5, 10],
)

# --- System ---
SYSTEM_INFO = Info(
    "aiops_system",
    "System information",
)
