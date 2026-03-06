# Docker Build Failures

## Common Errors

### Image not found
**Pattern**: `manifest unknown`, `pull access denied`
**Root Cause**: Docker image tag doesn't exist in registry
**Fix**:
1. Verify the image name and tag exist
2. Check registry authentication (docker login)
3. Use specific version tags instead of `latest`

### Build context errors
**Pattern**: `ERROR: failed to solve`, `COPY failed`
**Root Cause**: Files referenced in Dockerfile not in build context
**Fix**:
1. Check .dockerignore isn't excluding needed files
2. Verify file paths relative to build context
3. Ensure multi-stage build references correct stage names

### Docker daemon not available
**Pattern**: `Cannot connect to the Docker daemon`
**Fix**:
1. Ensure Docker daemon is running on the Jenkins agent
2. Check Docker socket permissions
3. Verify the Jenkins user is in the docker group

### Out of disk space
**Pattern**: `no space left on device`
**Fix**:
1. Run `docker system prune` on build agents
2. Increase disk allocation
3. Add periodic cleanup to agent maintenance
