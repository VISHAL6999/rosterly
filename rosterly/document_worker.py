"""Disposable, time-limited extraction subprocess; stdout is a JSON result only."""

import base64
import json
import os
import sys


def main():
    try:
        if os.name == "posix":
            import resource

            resource.setrlimit(resource.RLIMIT_CPU, (25, 25))
            resource.setrlimit(resource.RLIMIT_FSIZE, (40_000_000, 40_000_000))
            if sys.platform.startswith("linux"):
                resource.setrlimit(resource.RLIMIT_AS, (1_000_000_000, 1_000_000_000))
        from .documents import extract_document, DocumentError

        payload = json.loads(sys.stdin.buffer.read(5_400_001))
        result = extract_document(
            payload["name"], base64.b64decode(payload["content"], validate=True)
        )
        print(json.dumps({"result": result}, ensure_ascii=True))
    except Exception as error:
        message = (
            str(error)
            if isinstance(error, ValueError)
            else "Document extraction failed. Try a smaller file or CSV template."
        )
        print(json.dumps({"error": message}))


if __name__ == "__main__":
    main()
