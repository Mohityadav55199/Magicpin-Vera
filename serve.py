"""Dependency-free HTTP adapter for testing and one-worker challenge deployment."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
from urllib.parse import urlsplit

from vera.engine import Engine, MAX_BODY
from vera.config import load_env


def create_server(host: str, port: int, engine: Engine|None=None):
    engine=engine if engine is not None else Engine()

    class Handler(BaseHTTPRequestHandler):
        server_version="VeraChallenge/0.2"
        sys_version=""

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def _send(self,status,result):
            data=json.dumps(result,ensure_ascii=False,allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(data)

        def _dispatch(self,method):
            path=urlsplit(self.path).path
            body=None
            if method=="POST":
                try: length=int(self.headers.get("Content-Length","0"))
                except ValueError: return self._send(400,{"reason":"invalid_content_length"})
                if length<0 or length>MAX_BODY:
                    self.close_connection=True
                    return self._send(413,{"reason":"payload_too_large"})
                try:
                    raw=self.rfile.read(length)
                    body=json.loads(raw.decode("utf-8")) if raw else {}
                except (UnicodeError,ValueError,TimeoutError):
                    self.close_connection=True
                    return self._send(400,{"reason":"invalid_json"})
            try:
                status,result=engine.dispatch(method,path,body)
                self._send(status,result)
            except (BrokenPipeError,ConnectionResetError,TimeoutError):
                self.close_connection=True
            except Exception as exc:
                # Never log payloads, secrets, or tracebacks with business context.
                print(f"Internal request error: {type(exc).__name__}",file=sys.stderr)
                self._send(500,{"reason":"internal_error"})

        def do_GET(self): self._dispatch("GET")
        def do_POST(self): self._dispatch("POST")
        def log_message(self, fmt, *args):
            # No default request logging; judge traffic can contain context IDs.
            return

    server=ThreadingHTTPServer((host,port),Handler)
    server.daemon_threads=True
    return server


def main():
    load_env()
    ap=argparse.ArgumentParser()
    ap.add_argument("--host",default=os.getenv("VERA_HOST","127.0.0.1"))
    ap.add_argument("--port",type=int,default=int(os.getenv("PORT","8080")))
    args=ap.parse_args()
    server=create_server(args.host,args.port)
    print(f"Vera challenge server listening at {args.host}:{server.server_port}",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__=="__main__": main()
