# General CI/CD Troubleshooting

## Git Errors

### Authentication failure
**Pattern**: `Authentication failed`, `could not read Username`
**Fix**: Refresh credentials, check SSH keys, update stored tokens

### Checkout failure
**Pattern**: `fatal: reference is not a tree`
**Fix**: Fetch all refs, verify branch exists, check shallow clone depth

## Infrastructure

### Agent offline
**Pattern**: `offline`, `Connection refused`
**Fix**: Check Jenkins agent health, restart agent, verify network

### Disk space
**Pattern**: `No space left on device`
**Fix**: Clean workspace, prune Docker, archive old builds

### Timeout
**Pattern**: `Build timed out`
**Fix**: Increase timeout, optimize build steps, check for deadlocks

## NPM/Node Errors

### Module not found
**Pattern**: `npm ERR! 404`, `Module not found`
**Fix**: Check package name, verify registry access, clear npm cache

### Permission errors
**Pattern**: `EACCES`, `permission denied`
**Fix**: Fix file permissions, avoid running as root, use `--unsafe-perm`

## Python Errors

### Package not found
**Pattern**: `No matching distribution found`
**Fix**: Check Python version compatibility, verify package name, check index URL

## Terraform Errors

### State lock
**Pattern**: `Error locking state`
**Fix**: Force unlock if safe, check who holds the lock

### Provider errors
**Pattern**: `Error: Failed to query available provider packages`
**Fix**: Check provider version constraints, verify network access to registry
