--- a/src/core/video_service.py
+++ b/src/core/video_service.py
@@
-import httpx
+# --------------------------------------------------------------------------- #
+# HTTP client – we prefer ``httpx`` (async‑friendly) but fall back to the std‑lib
+# --------------------------------------------------------------------------- #
+try:
+    import httpx  # type: ignore
+except ModuleNotFoundError:  # pragma: no cover
+    # ``httpx`` is a runtime dependency; the app should never reach this point
+    # if the requirements are installed correctly.  Still, we provide a graceful
+    # degradation path so the app can start and give a clear message in the logs.
+    import urllib.request as _urllib
+    import logging
+
+    logging.getLogger(__name__).warning(
+        "httpx not found – falling back to urllib.request. "
+        "Install httpx (`pip install httpx`) for better performance."
+    )
+
+    class _FallbackClient:
+        \"\"\"Very small subset of the httpx API used in this project.\n+\n+        Only the ``get(...).content`` pattern is needed for downloading the\n+        video file produced by Replicate.  If you need more advanced features\n+        (streaming, time‑outs, retries) install ``httpx``.\n+        \"\"\"
+
+        @staticmethod
+        def get(url: str):
+            class _Response:
+                def __init__(self, data: bytes):
+                    self.content = data
+
+            with _urllib.urlopen(url) as resp:  # noqa: S310 – trusted URL from Replicate
+                return _Response(resp.read())
+
+    httpx = _FallbackClient()  # type: ignore
