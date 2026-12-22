# Local connection recovery

Read-only page requests retry after network, timeout, server, or gateway errors.
They make two quick attempts, then check every 30 seconds while mounted. Returning
online or focusing the page triggers another attempt. Writes and authentication
denials are never automatically retried by this mechanism.

The 🛠️ status offers a manual retry. Other errors retain their normal error
details. The page error boundary also offers a reload action.

## Isolated Windows preview

The watchdog uses the existing isolated preview database and private runtime
configuration under `tmp/free-staging-20261221`. It never creates a tunnel or
replaces processes occupying the preview ports. Keep its terminal open while
using the preview.

From the repository root, build the frontend with the local proxy configuration.

```powershell
$env:NEXT_PUBLIC_API_URL = '/api/v1'
$env:AGROVERSE_LOCAL_PREVIEW_PROXY = 'true'
$env:LOCAL_API_PROXY_TARGET = 'http://127.0.0.1:8100'
Push-Location frontend
node node_modules/next/dist/bin/next build
Pop-Location
python scripts/watch_local_preview.py --state-dir tmp/free-staging-20261221
```

Open http://127.0.0.1:3100/. The API readiness endpoint is
http://127.0.0.1:8100/ready. The supervisor checks the API, web process and
research worker, and restarts only processes it started after repeated failures.
It can restart the isolated database if it stops. Logs stay in the preview
directory. Stop with Ctrl+C. Rebuild after source changes.

This is local process recovery. It cannot repair source bugs, external outages,
disk corruption, or an unavailable network. Production monitoring and incident
response need separate configuration and authorization.
