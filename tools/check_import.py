"""Run explicitly with python tools/check_import.py after packaging both Spring apps."""
import json
import os
import re
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
AUTH = ROOT.parent / "UserAuthService"
PRODUCTS = [
    dict(id=1, title="Cedar bowl", description="Small bowl", category="Kitchen", price=12.5, thumbnail="/bowl.png"),
    dict(id=2, title="Glass cup", description="Clear cup", category="Kitchen", price=4, thumbnail="/cup.png"),
]


class Supplier(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/products?limit=0":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"products": PRODUCTS, "total": len(PRODUCTS)}).encode())


def call(url, status=200, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None if body is None else json.dumps(body).encode()
    request = Request(url, data=data, headers=headers)
    try:
        response = build_opener(ProxyHandler({})).open(request, timeout=30)
    except HTTPError as error:
        response = error
    with response:
        if response.status != status:
            raise RuntimeError(f"{url}: expected {status}, got {response.status}")
        if status >= 400:
            return
        value = response.read().decode()
        return json.loads(value) if "json" in response.headers.get_content_type() else value


def stop(process):
    if process.poll() is None:
        if os.name == "nt":
            # Java launchers and the MySQL monitor can each own a child process.
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=True,
                           stdout=subprocess.DEVNULL)
        else:
            process.terminate()
        process.wait(timeout=30)
        if os.name == "nt":
            time.sleep(1)


def start(stack, folder, name, args, env, pattern):
    log = folder / (name + ".log")
    with log.open("wb") as output:
        process = subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT, env=env)
    stack.callback(stop, process)
    for _ in range(600):
        content = log.read_text(errors="replace")
        match = re.search(pattern, content)
        if match:
            print(name, "ready", flush=True)
            return match
        if process.poll() is not None:
            break
        time.sleep(.25)
    causes = re.findall(r"Caused by: ([\w.]+)", content)
    raise RuntimeError(f"{name} startup failed: {causes[-3:]}")


def spring(stack, folder, project, env, database, *options):
    jar, = (project / "target").glob("*.jar")
    args = ["java", "-jar", str(jar), "--server.port=0", "--server.address=127.0.0.1",
            "--spring.datasource.url=" + database, "--spring.datasource.username=root", *options]
    match = start(stack, folder, project.name, args, env, r"Tomcat started on port (\d+)")
    return "http://127.0.0.1:" + match.group(1)


def verify(auth, catalog):
    jwks = call(auth + "/.well-known/jwks.json")
    if not any(key.get("kty") == "RSA" and key.get("n") and key.get("e") for key in jwks["keys"]):
        raise RuntimeError("Missing RSA signing key")
    print("JWKS HTTP 200, RSA key present")
    credentials = {"email": "import@example.test", "password": secrets.token_hex(20)}
    call(auth + "/auth/signup", 201, credentials)
    token = call(auth + "/auth/login", 200, credentials)["token"]
    endpoint = catalog + "/internal/products/import"
    call(endpoint, 401, {})
    if call(catalog + "/products") != []:
        raise RuntimeError("Expected empty catalog before authenticated import")
    print("Anonymous POST HTTP 401, initial catalog empty")
    result = call(endpoint, 200, {}, token)
    print("Authenticated POST HTTP 200:", result)
    rows = call(catalog + "/products")
    print("GET /products HTTP 200:", len(rows), "products")
    if result != f"Imported {len(PRODUCTS)} products" or len(rows) != len(PRODUCTS):
        raise RuntimeError("Import count mismatch")
    if len({UUID(row["id"]) for row in rows}) != len(rows):
        raise RuntimeError("Duplicate product UUID")
    expected = sorted((p["title"], p["price"], p["description"], p["category"], p["thumbnail"]) for p in PRODUCTS)
    actual = sorted((p["name"], p["price"], p["description"], p["category"]["name"], p["imageUrl"]) for p in rows)
    if actual != expected:
        raise RuntimeError("Catalog differs from supplier fixture")
    print("Verified distinct UUIDs and all mapped product fields")


def main():
    with tempfile.TemporaryDirectory(prefix="shopnest-import-") as tmp, ExitStack() as stack:
        folder = Path(tmp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        password = secrets.token_hex(24)
        init = folder / "init.sql"
        init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\nCREATE DATABASE catalog;\nCREATE DATABASE identitydb;\n")
        mysql = ["mysqld", "--no-defaults", "--datadir=" + str(folder / "data"), "--console"]
        subprocess.run(mysql + ["--initialize-insecure"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        start(stack, folder, "mysql", mysql + ["--bind-address=127.0.0.1", f"--port={port}", "--mysqlx=OFF",
              "--init-file=" + str(init)], os.environ, "ready for connections")
        supplier = stack.enter_context(HTTPServer(("127.0.0.1", 0), Supplier))
        threading.Thread(target=supplier.serve_forever, daemon=True).start()
        stack.callback(supplier.shutdown)
        env = dict(os.environ, DB_PASSWORD=password, SPRING_DATASOURCE_PASSWORD=password,
                   GOOGLE_CLIENT_ID="fixture", GOOGLE_CLIENT_SECRET="fixture", GITHUB_CLIENT_ID="fixture",
                   GITHUB_CLIENT_SECRET="fixture", GROQ_API_KEY="fixture", GROQ_URL="http://127.0.0.1:1")
        db = f"jdbc:mysql://127.0.0.1:{port}/"
        if os.environ.get("SHOPNEST_RUN_UNIT_TESTS") == "1":
            tests = dict(env, SPRING_DATASOURCE_URL=db + "catalog_tests?createDatabaseIfNotExist=true")
            wrapper = ROOT / ("mvnw.cmd" if os.name == "nt" else "mvnw")
            subprocess.run([str(wrapper), "test"], env=tests, cwd=ROOT, check=True,
                           stdout=folder.joinpath("tests.log").open("wb"))
            print("ShopNest Maven tests passed")
        auth = spring(stack, folder, AUTH, env, db + "identitydb")
        catalog = spring(stack, folder, ROOT, env, db + "catalog",
                         "--shopnest.auth.jwk-set-uri=" + auth + "/.well-known/jwks.json",
                         "--dummyjson.url=http://127.0.0.1:" + str(supplier.server_port))
        verify(auth, catalog)


if __name__ == "__main__":
    main()
