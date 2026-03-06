# Kubernetes Deployment Failures

## Common Errors

### ImagePullBackOff
**Pattern**: `ImagePullBackOff`, `ErrImagePull`
**Root Cause**: Kubernetes cannot pull the container image
**Fix**:
1. Verify the image exists in the registry
2. Check imagePullSecrets are configured
3. Verify registry credentials are not expired
4. Check network policies allow registry access

### CrashLoopBackOff
**Pattern**: `CrashLoopBackOff`
**Root Cause**: Container starts and crashes repeatedly
**Fix**:
1. Check container logs: `kubectl logs <pod>`
2. Verify environment variables and config
3. Check resource limits (memory/CPU)
4. Verify health check endpoints

### OOMKilled
**Pattern**: `OOMKilled`
**Root Cause**: Container exceeded memory limit
**Fix**:
1. Increase memory limits in deployment spec
2. Profile application memory usage
3. Check for memory leaks

### Deployment timeout
**Pattern**: `deadline exceeded`, `ProgressDeadlineExceeded`
**Fix**:
1. Increase deployment timeout
2. Check pod scheduling (node resources)
3. Verify readiness probes
