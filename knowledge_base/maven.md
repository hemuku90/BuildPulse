# Maven Dependency Failures

## Common Errors

### Could not resolve dependencies
**Pattern**: `Could not resolve dependencies for project`
**Root Cause**: Missing or unavailable Maven dependency
**Fix**:
1. Check if the dependency exists in the configured repository
2. Verify the version number is correct
3. Check if a corporate proxy/mirror is accessible
4. Run `mvn dependency:tree` to identify conflicts
5. Clear local cache: `rm -rf ~/.m2/repository`

### Plugin resolution failure
**Pattern**: `Plugin not found in any plugin repository`
**Fix**: Add the correct plugin repository to pom.xml or settings.xml

### Version conflict
**Pattern**: `Detected Maven version conflict`
**Fix**: Use `<dependencyManagement>` to pin versions, or add exclusions

### Repository unreachable
**Pattern**: `Could not transfer artifact`, `Connection refused`
**Fix**: Check network access to Maven Central or corporate Nexus/Artifactory
