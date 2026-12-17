"""Herramientas de desarrollo: Python (python, pip, venv, pytest, uvicorn/fastapi, flask, django), Java (java, javac,
mvn, gradle), Symfony (symfony, bin/console), NestJS (nest, tsc), Groovy y Claude Code (claude).

Repos de ejemplo creados perezosamente al primer uso: ~/repos/py-api (FastAPI + PyTest), ~/repos/java-orders
(Maven/Gradle + JUnit 5), ~/repos/symfony-shop y ~/repos/nest-api.

El código Python de los usuarios se ejecuta DE VERDAD pero aislado (ver _pysandbox.py): si rompes una función o un
test, pytest falla. Los tests JUnit se traducen a Python (subconjunto de Java) y se ejecutan en el mismo sandbox.
"""
import json
import posixpath
import random
import re
import uuid

from . import COMMANDS, HELP, command
from . import _pysandbox
from .. import gitsim
from ..util import Fail, Result, now, parse_flags, sha
from .linux import join

A_DEV = "Desarrollo y MLOps"
A_LANG = "Lenguajes y build"
PYVER = "3.10.12"
JAVAVER = "17.0.13"


def soft_command(*names, **kw):
    """Registra sólo los nombres libres (no pisa comandos de otros módulos)."""
    free = [n for n in names if n not in COMMANDS]
    return command(*free, **kw) if free else (lambda fn: fn)


def _owner(sess):
    return sess.file_owner()


def _w(sess, path, content, mode="644"):
    sess.vfs.write(path, content, owner=_owner(sess), mode=mode, make_parents=True)


# ====================================================================== repos de ejemplo
PY_API = {
    "README.md": "# py-api\n\nAPI de catálogo y pedidos con FastAPI.\n\n```bash\npython3 -m venv .venv\nsource .venv/bin/activate\n"
                 "pip install -r requirements-dev.txt\npytest -q --cov=app\nuvicorn app.main:app --reload\n```\n",
    ".gitignore": ".venv/\n__pycache__/\n.pytest_cache/\n.coverage\n",
    "requirements.txt": "fastapi==0.115.6\nuvicorn[standard]==0.32.1\npydantic==2.10.3\n",
    "requirements-dev.txt": "-r requirements.txt\npytest==8.3.4\npytest-cov==6.0.0\nhttpx==0.28.1\n",
    "pyproject.toml": "[project]\nname = \"py-api\"\nversion = \"1.2.0\"\nrequires-python = \">=3.10\"\n\n[tool.pytest.ini_options]\ntestpaths = [\"tests\"]\naddopts = \"-ra\"\n",
    "Dockerfile": "FROM python:3.12-slim\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install --no-cache-dir -r requirements.txt\nCOPY app ./app\n"
                  "USER 1000\nCMD [\"uvicorn\", \"app.main:app\", \"--host\", \"0.0.0.0\", \"--port\", \"8000\"]\n",
    "app/__init__.py": "",
    "app/pricing.py": '"""Reglas de precios del catálogo."""\nVAT_RATE = 0.21\n\n\ndef apply_discount(price: float, percent: int) -> float:\n'
                      '    if percent < 0 or percent > 100:\n        raise ValueError("percent must be between 0 and 100")\n'
                      '    return round(price * (100 - percent) / 100, 2)\n\n\ndef with_vat(price: float, rate: float = VAT_RATE) -> float:\n'
                      '    return round(price * (1 + rate), 2)\n\n\ndef cart_total(items: list) -> float:\n'
                      '    subtotal = sum(i["price"] * i["qty"] for i in items)\n    shipping = 0.0 if subtotal >= 50 else 4.99\n'
                      '    return round(subtotal + shipping, 2)\n',
    "app/models.py": "from pydantic import BaseModel, Field\n\n\nclass Product(BaseModel):\n    id: int\n    name: str\n    price: float = Field(gt=0)\n"
                     "    stock: int = 0\n\n\nclass OrderIn(BaseModel):\n    product_id: int\n    qty: int = Field(ge=1)\n",
    "app/main.py": 'from fastapi import FastAPI, HTTPException\n\nfrom app.models import OrderIn, Product\nfrom app.pricing import with_vat\n\n'
                   'app = FastAPI(title="py-api", version="1.2.0")\n\nPRODUCTS = {\n    1: Product(id=1, name="Teclado", price=49.9, stock=12),\n'
                   '    2: Product(id=2, name="Raton", price=19.5, stock=0),\n}\n\n\n@app.get("/health")\ndef health():\n    return {"status": "ok"}\n\n\n'
                   '@app.get("/products")\ndef list_products():\n    return [p.model_dump() for p in PRODUCTS.values()]\n\n\n'
                   '@app.get("/products/{product_id}")\ndef get_product(product_id: int):\n    if product_id not in PRODUCTS:\n'
                   '        raise HTTPException(status_code=404, detail="Product not found")\n    p = PRODUCTS[product_id]\n'
                   '    return {**p.model_dump(), "price_with_vat": with_vat(p.price)}\n\n\n@app.post("/orders", status_code=201)\n'
                   'def create_order(order: OrderIn):\n    p = PRODUCTS.get(order.product_id)\n    if p is None:\n'
                   '        raise HTTPException(status_code=404, detail="Product not found")\n    if p.stock < order.qty:\n'
                   '        raise HTTPException(status_code=409, detail="Insufficient stock")\n'
                   '    return {"product_id": p.id, "qty": order.qty, "total": round(p.price * order.qty, 2)}\n',
    "tests/__init__.py": "",
    "tests/test_pricing.py": 'import pytest\n\nfrom app.pricing import apply_discount, cart_total, with_vat\n\n\ndef test_apply_discount():\n'
                             '    assert apply_discount(100, 10) == 90.0\n\n\n@pytest.mark.parametrize("price,percent,expected", [(80, 25, 60.0), (19.99, 0, 19.99), (10, 100, 0.0)])\n'
                             'def test_apply_discount_params(price, percent, expected):\n    assert apply_discount(price, percent) == expected\n\n\n'
                             'def test_invalid_discount():\n    with pytest.raises(ValueError):\n        apply_discount(10, 120)\n\n\n'
                             'def test_with_vat():\n    assert with_vat(100) == pytest.approx(121.0)\n\n\n'
                             'def test_cart_total_free_shipping():\n    assert cart_total([{"price": 25, "qty": 2}]) == 50.0\n\n\n'
                             'def test_cart_total_with_shipping():\n    assert cart_total([{"price": 10, "qty": 1}]) == 14.99\n',
    "tests/test_api.py": 'from fastapi.testclient import TestClient\n\nfrom app.main import app\n\nclient = TestClient(app)\n\n\ndef test_health():\n'
                         '    r = client.get("/health")\n    assert r.status_code == 200\n    assert r.json() == {"status": "ok"}\n\n\n'
                         'def test_product_not_found():\n    assert client.get("/products/99").status_code == 404\n\n\n'
                         'def test_create_order():\n    r = client.post("/orders", json={"product_id": 1, "qty": 2})\n    assert r.status_code == 201\n'
                         '    assert r.json()["total"] == 99.8\n\n\ndef test_create_order_without_stock():\n'
                         '    r = client.post("/orders", json={"product_id": 2, "qty": 1})\n    assert r.status_code == 409\n',
}

JAVA_ORDERS = {
    "README.md": "# java-orders\n\nServicio de pedidos (Spring Boot 3, Java 17).\n\n```bash\nmvn -q test\nmvn package\njava -jar target/orders-service-1.4.0.jar\n"
                 "./gradlew test   # alternativa con Gradle\n```\n",
    ".gitignore": "target/\nbuild/\n.gradle/\n*.class\n",
    "pom.xml": """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.3.5</version>
  </parent>
  <groupId>com.tienda</groupId>
  <artifactId>orders-service</artifactId>
  <version>1.4.0</version>
  <packaging>jar</packaging>
  <properties>
    <java.version>17</java.version>
  </properties>
  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
</project>
""",
    "build.gradle": "plugins {\n    id 'java'\n    id 'org.springframework.boot' version '3.3.5'\n    id 'io.spring.dependency-management' version '1.1.6'\n}\n\n"
                    "group = 'com.tienda'\nversion = '1.4.0'\njava { toolchain { languageVersion = JavaLanguageVersion.of(17) } }\n\n"
                    "repositories { mavenCentral() }\n\ndependencies {\n    implementation 'org.springframework.boot:spring-boot-starter-web'\n"
                    "    testImplementation 'org.springframework.boot:spring-boot-starter-test'\n}\n\ntest { useJUnitPlatform() }\n",
    "settings.gradle": "rootProject.name = 'orders-service'\n",
    "src/main/java/com/tienda/orders/OrdersApplication.java": "package com.tienda.orders;\n\nimport org.springframework.boot.SpringApplication;\n"
        "import org.springframework.boot.autoconfigure.SpringBootApplication;\n\n@SpringBootApplication\npublic class OrdersApplication {\n\n"
        "    public static void main(String[] args) {\n        SpringApplication.run(OrdersApplication.class, args);\n    }\n}\n",
    "src/main/java/com/tienda/orders/OrderController.java": "package com.tienda.orders;\n\nimport org.springframework.web.bind.annotation.*;\n\n"
        "@RestController\n@RequestMapping(\"/api/orders\")\npublic class OrderController {\n\n    private final OrderService service = new OrderService();\n\n"
        "    @GetMapping(\"/health\")\n    public String health() {\n        return \"ok\";\n    }\n\n"
        "    @GetMapping(\"/quote\")\n    public double quote(@RequestParam double amount, @RequestParam int discount) {\n"
        "        return service.withVat(service.applyDiscount(amount, discount));\n    }\n}\n",
    "src/main/java/com/tienda/orders/OrderService.java": """package com.tienda.orders;

public class OrderService {

    public static final double VAT = 0.21;

    public double applyDiscount(double amount, int percent) {
        if (percent < 0 || percent > 100) {
            throw new IllegalArgumentException("percent must be between 0 and 100");
        }
        return round2(amount * (100 - percent) / 100.0);
    }

    public double withVat(double amount) {
        return round2(amount * (1 + VAT));
    }

    public double shippingCost(double amount) {
        if (amount >= 50.0) {
            return 0.0;
        }
        return 4.99;
    }

    public String paymentStatus(int paidCents, int totalCents) {
        if (paidCents == 0) {
            return "PENDING";
        } else if (paidCents < totalCents) {
            return "PARTIAL";
        }
        return "PAID";
    }

    static double round2(double value) {
        return Math.round(value * 100.0) / 100.0;
    }
}
""",
    "src/test/java/com/tienda/orders/OrderServiceTest.java": """package com.tienda.orders;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class OrderServiceTest {

    private final OrderService service = new OrderService();

    @Test
    void appliesDiscount() {
        assertEquals(90.0, service.applyDiscount(100.0, 10), 0.001);
    }

    @Test
    void rejectsInvalidPercent() {
        assertThrows(IllegalArgumentException.class, () -> service.applyDiscount(100.0, 120));
    }

    @Test
    void addsVat() {
        assertEquals(121.0, service.withVat(100.0), 0.001);
    }

    @Test
    void freeShippingFrom50() {
        assertEquals(0.0, service.shippingCost(50.0));
        assertEquals(4.99, service.shippingCost(49.99));
    }

    @Test
    void paymentStatus() {
        assertEquals("PENDING", service.paymentStatus(0, 1000));
        assertEquals("PARTIAL", service.paymentStatus(500, 1000));
        assertEquals("PAID", service.paymentStatus(1000, 1000));
    }
}
""",
}

SYMFONY_SHOP = {
    "composer.json": json.dumps({"name": "tienda/symfony-shop", "type": "project", "require": {"php": ">=8.2", "symfony/framework-bundle": "7.2.*",
                                 "symfony/twig-bundle": "7.2.*", "doctrine/orm": "^3.3", "doctrine/doctrine-migrations-bundle": "^3.3"},
                                 "require-dev": {"symfony/maker-bundle": "^1.61", "phpunit/phpunit": "^11.5"}}, indent=4) + "\n",
    ".env": "APP_ENV=dev\nAPP_SECRET=change_me\nDATABASE_URL=\"mysql://app:app@127.0.0.1:3306/shop?serverVersion=8.0\"\n",
    "src/Kernel.php": "<?php\n\nnamespace App;\n\nuse Symfony\\Bundle\\FrameworkBundle\\Kernel\\MicroKernelTrait;\nuse Symfony\\Component\\HttpKernel\\Kernel as BaseKernel;\n\n"
                      "class Kernel extends BaseKernel\n{\n    use MicroKernelTrait;\n}\n",
    "src/Controller/ProductController.php": "<?php\n\nnamespace App\\Controller;\n\nuse Symfony\\Bundle\\FrameworkBundle\\Controller\\AbstractController;\n"
        "use Symfony\\Component\\HttpFoundation\\Response;\nuse Symfony\\Component\\Routing\\Attribute\\Route;\n\nclass ProductController extends AbstractController\n{\n"
        "    #[Route('/products', name: 'product_index', methods: ['GET'])]\n    public function index(): Response\n    {\n"
        "        return $this->render('product/index.html.twig', ['products' => []]);\n    }\n\n"
        "    #[Route('/products/{id}', name: 'product_show', methods: ['GET'])]\n    public function show(int $id): Response\n    {\n"
        "        return $this->render('product/show.html.twig', ['id' => $id]);\n    }\n}\n",
    "config/packages/framework.yaml": "framework:\n    secret: '%env(APP_SECRET)%'\n    session: true\n",
    "config/routes.yaml": "controllers:\n    resource:\n        path: ../src/Controller/\n        namespace: App\\Controller\n    type: attribute\n",
    "config/services.yaml": "services:\n    _defaults:\n        autowire: true\n        autoconfigure: true\n    App\\:\n        resource: '../src/'\n",
    "templates/base.html.twig": "<!DOCTYPE html>\n<html>\n<head><title>{% block title %}Shop{% endblock %}</title></head>\n<body>{% block body %}{% endblock %}</body>\n</html>\n",
    "templates/product/index.html.twig": "{% extends 'base.html.twig' %}\n\n{% block body %}\n<h1>Productos</h1>\n<ul>\n{% for p in products %}\n  <li>{{ p.name }}</li>\n{% endfor %}\n</ul>\n{% endblock %}\n",
    "templates/product/show.html.twig": "{% extends 'base.html.twig' %}\n\n{% block body %}<h1>Producto {{ id }}</h1>{% endblock %}\n",
    "migrations/.gitkeep": "",
    ".gitignore": "/vendor/\n/var/\n/.env.local\n",
}


def _nest_files(name):
    return {
        "package.json": json.dumps({"name": name, "version": "0.1.0", "private": True,
                                    "scripts": {"build": "nest build", "start": "nest start", "start:dev": "nest start --watch", "test": "jest"},
                                    "dependencies": {"@nestjs/common": "^10.4.15", "@nestjs/core": "^10.4.15", "@nestjs/platform-express": "^10.4.15",
                                                     "reflect-metadata": "^0.2.2", "rxjs": "^7.8.1"},
                                    "devDependencies": {"@nestjs/cli": "^10.4.9", "@nestjs/testing": "^10.4.15", "typescript": "^5.7.2", "jest": "^29.7.0",
                                                        "ts-jest": "^29.2.5"}}, indent=2) + "\n",
        "nest-cli.json": json.dumps({"$schema": "https://json.schemastore.org/nest-cli", "collection": "@nestjs/schematics", "sourceRoot": "src"}, indent=2) + "\n",
        "tsconfig.json": json.dumps({"compilerOptions": {"module": "commonjs", "declaration": True, "emitDecoratorMetadata": True,
                                                         "experimentalDecorators": True, "target": "ES2021", "outDir": "./dist", "baseUrl": "./", "strict": True}}, indent=2) + "\n",
        ".gitignore": "/dist\n/node_modules\n",
        "src/main.ts": "import { NestFactory } from '@nestjs/core';\nimport { AppModule } from './app.module';\n\nasync function bootstrap() {\n"
                       "  const app = await NestFactory.create(AppModule);\n  await app.listen(process.env.PORT ?? 3000);\n}\nbootstrap();\n",
        "src/app.module.ts": "import { Module } from '@nestjs/common';\nimport { AppController } from './app.controller';\nimport { AppService } from './app.service';\n\n"
                             "@Module({\n  imports: [],\n  controllers: [AppController],\n  providers: [AppService],\n})\nexport class AppModule {}\n",
        "src/app.controller.ts": "import { Controller, Get } from '@nestjs/common';\nimport { AppService } from './app.service';\n\n@Controller()\n"
                                 "export class AppController {\n  constructor(private readonly appService: AppService) {}\n\n  @Get()\n  getHello(): string {\n"
                                 "    return this.appService.getHello();\n  }\n\n  @Get('health')\n  health(): { status: string } {\n    return { status: 'ok' };\n  }\n}\n",
        "src/app.service.ts": "import { Injectable } from '@nestjs/common';\n\n@Injectable()\nexport class AppService {\n  getHello(): string {\n"
                              "    return 'Hello World!';\n  }\n}\n",
        "test/app.e2e-spec.ts": "import { Test } from '@nestjs/testing';\nimport { AppModule } from '../src/app.module';\n\ndescribe('AppController (e2e)', () => {\n"
                                "  it('/ (GET)', async () => {\n    const moduleRef = await Test.createTestingModule({ imports: [AppModule] }).compile();\n"
                                "    expect(moduleRef).toBeDefined();\n  });\n});\n",
    }


def _write_tree(sess, root, files, scripts=()):
    vfs = sess.wvfs() if sess.host["type"] == "workstation" else sess.vfs
    vfs.mkdir(root, parents=True, owner=_owner(sess))
    for rel, content in files.items():
        p = posixpath.join(root, rel)
        vfs.write(p, content, owner=_owner(sess), mode="755" if rel in scripts else "644", make_parents=True)


def _wrapper_scripts(root, project):
    out = {}
    if project == "java":
        for tool in ("mvnw", "gradlew"):
            out[tool] = f"#!/bin/sh\n# (simulador) wrapper de {'Maven' if tool == 'mvnw' else 'Gradle'}\ncd {root} && {tool[:-1] if tool == 'mvnw' else 'gradle'} $1 $2 $3 $4 $5 $6 $7 $8 $9\n"
    if project == "symfony":
        out["bin/console"] = f"#!/usr/bin/env php\n# (simulador) front controller de consola de Symfony\nphp {root}/bin/console $1 $2 $3 $4 $5 $6 $7 $8 $9\n"
    return out


def ensure_repos(sess):
    """Crea (una sola vez) los repos de ejemplo de esta sección en ~/repos."""
    if sess.host["type"] != "workstation":
        return
    done = sess.state.setdefault("devtools_seeded", [])
    if len(done) >= 4:
        return
    from .lang import _deps_hash
    vfs = sess.wvfs()
    home = sess.home
    specs = [("py-api", lambda r: (PY_API, ()), "Añade endpoint de pedidos"),
             ("java-orders", lambda r: ({**JAVA_ORDERS, **_wrapper_scripts(r, "java")}, ("mvnw", "gradlew")), "Servicio de pedidos con descuentos e IVA"),
             ("symfony-shop", lambda r: ({**SYMFONY_SHOP, **_wrapper_scripts(r, "symfony")}, ("bin/console",)), "Catálogo Symfony 7"),
             ("nest-api", lambda r: (_nest_files("nest-api"), ()), "Scaffold NestJS")]
    for name, build, msg in specs:
        if name in done:
            continue
        root = f"{home}/repos/{name}"
        if not vfs.exists(root):
            files, scripts = build(root)
            if name == "nest-api":
                pkg = json.loads(files["package.json"])
                files["package-lock.json"] = json.dumps({"name": pkg["name"], "version": pkg["version"], "lockfileVersion": 3,
                                                         "deps_hash": _deps_hash(pkg), "packages": {}}) + "\n"
            _write_tree(sess, root, files, scripts)
            try:
                gitsim.init_seed_repo(sess.store, vfs, root, ["Initial commit", msg], sess.username, f"git@github.com:tienda/{name}.git")
            except Exception:
                pass
        done.append(name)
    sess.save()


# ====================================================================== entornos Python / pip
INDEX = {
    "pip": ("24.3.1", []), "setuptools": ("75.6.0", []), "wheel": ("0.45.1", []),
    "fastapi": ("0.115.6", ["starlette", "pydantic", "typing-extensions"]), "fastapi-cli": ("0.0.7", ["typer", "uvicorn"]),
    "starlette": ("0.41.3", ["anyio"]), "anyio": ("4.7.0", ["idna", "sniffio", "exceptiongroup"]), "idna": ("3.10", []),
    "sniffio": ("1.3.1", []), "exceptiongroup": ("1.2.2", []), "typer": ("0.15.1", ["click", "rich"]), "rich": ("13.9.4", []),
    "pydantic": ("2.10.3", ["pydantic-core", "annotated-types", "typing-extensions"]), "pydantic-core": ("2.27.1", ["typing-extensions"]),
    "annotated-types": ("0.7.0", []), "typing-extensions": ("4.12.2", []),
    "uvicorn": ("0.32.1", ["click", "h11"]), "click": ("8.1.7", []), "h11": ("0.14.0", []), "uvloop": ("0.21.0", []),
    "httptools": ("0.6.4", []), "watchfiles": ("1.0.3", ["anyio"]), "websockets": ("14.1", []), "python-dotenv": ("1.0.1", []), "pyyaml": ("6.0.2", []),
    "httpx": ("0.28.1", ["httpcore", "certifi", "idna", "anyio"]), "httpcore": ("1.0.7", ["h11", "certifi"]), "certifi": ("2024.12.14", []),
    "pytest": ("8.3.4", ["pluggy", "iniconfig", "packaging", "tomli", "exceptiongroup"]), "pluggy": ("1.5.0", []), "iniconfig": ("2.0.0", []),
    "packaging": ("24.2", []), "tomli": ("2.2.1", []), "pytest-cov": ("6.0.0", ["pytest", "coverage"]), "coverage": ("7.6.9", []),
    "pytest-asyncio": ("0.25.0", ["pytest"]), "pytest-mock": ("3.14.0", ["pytest"]),
    "flask": ("3.1.0", ["werkzeug", "jinja2", "itsdangerous", "click", "blinker"]), "werkzeug": ("3.1.3", ["markupsafe"]),
    "jinja2": ("3.1.4", ["markupsafe"]), "markupsafe": ("3.0.2", []), "itsdangerous": ("2.2.0", []), "blinker": ("1.9.0", []),
    "django": ("5.1.4", ["asgiref", "sqlparse"]), "asgiref": ("3.8.1", []), "sqlparse": ("0.5.3", []), "djangorestframework": ("3.15.2", ["django"]),
    "requests": ("2.32.3", ["charset-normalizer", "idna", "urllib3", "certifi"]), "charset-normalizer": ("3.4.0", []), "urllib3": ("2.2.3", []),
    "numpy": ("2.2.0", []), "pandas": ("2.2.3", ["numpy", "python-dateutil", "pytz", "tzdata"]), "python-dateutil": ("2.9.0.post0", ["six"]),
    "six": ("1.17.0", []), "pytz": ("2024.2", []), "tzdata": ("2024.2", []), "pyarrow": ("18.1.0", []),
    "sqlalchemy": ("2.0.36", ["typing-extensions", "greenlet"]), "greenlet": ("3.1.1", []), "psycopg2-binary": ("2.9.10", []), "psycopg": ("3.2.3", []),
    "pymysql": ("1.1.1", []), "redis": ("5.2.1", []), "pymongo": ("4.10.1", ["dnspython"]), "dnspython": ("2.7.0", []), "pika": ("1.3.2", []),
    "mlflow": ("2.19.0", ["numpy", "pandas", "flask", "sqlalchemy", "requests", "packaging", "pyyaml"]),
    "scikit-learn": ("1.6.0", ["numpy", "scipy", "joblib", "threadpoolctl"]), "scipy": ("1.14.1", ["numpy"]), "joblib": ("1.4.2", []), "threadpoolctl": ("3.5.0", []),
    "pyspark": ("3.5.3", ["py4j"]), "py4j": ("0.10.9.7", []), "databricks-sdk": ("0.40.0", ["requests", "google-auth"]), "google-auth": ("2.37.0", []),
    "kafka-python": ("2.0.2", []), "confluent-kafka": ("2.6.1", []),
    "boto3": ("1.35.81", ["botocore", "jmespath", "s3transfer"]), "botocore": ("1.35.81", ["jmespath", "python-dateutil", "urllib3"]),
    "jmespath": ("1.0.1", []), "s3transfer": ("0.10.4", ["botocore"]),
    "anthropic": ("0.42.0", ["httpx", "pydantic", "anyio", "distro", "jiter", "sniffio", "typing-extensions"]), "distro": ("1.9.0", []), "jiter": ("0.8.2", []),
    "openai": ("1.58.1", ["httpx", "pydantic", "anyio", "distro", "jiter", "sniffio", "typing-extensions"]),
    "langchain": ("0.3.13", ["pydantic", "requests", "sqlalchemy", "pyyaml"]), "chromadb": ("0.5.23", ["numpy", "pydantic", "requests"]),
    "faiss-cpu": ("1.9.0.post1", ["numpy", "packaging"]),
    "black": ("24.10.0", ["click", "packaging", "platformdirs", "pathspec", "mypy-extensions"]), "platformdirs": ("4.3.6", []), "pathspec": ("0.12.1", []),
    "mypy-extensions": ("1.0.0", []), "ruff": ("0.8.4", []), "mypy": ("1.14.0", ["mypy-extensions", "typing-extensions"]), "gunicorn": ("23.0.0", ["packaging"]),
    "geopandas": ("1.0.1", ["pandas", "shapely", "pyproj"]), "shapely": ("2.0.6", ["numpy"]), "pyproj": ("3.7.0", ["certifi"]),
    "python-keycloak": ("4.7.3", ["requests"]), "ldap3": ("2.9.1", []),
}
EXTRAS = {("uvicorn", "standard"): ["uvloop", "httptools", "watchfiles", "websockets", "python-dotenv", "pyyaml"],
          ("fastapi", "standard"): ["fastapi-cli", "uvicorn", "httpx", "jinja2", "uvloop", "httptools", "watchfiles", "websockets", "python-dotenv"]}
CONSOLE_SCRIPTS = {"pytest": "pytest", "uvicorn": "uvicorn", "flask": "flask", "django": "django-admin", "fastapi-cli": "fastapi", "black": "black",
                   "ruff": "ruff", "mypy": "mypy", "gunicorn": "gunicorn", "mlflow": "mlflow"}
SUMMARY = {"fastapi": "FastAPI framework, high performance, easy to learn, fast to code, ready for production", "pytest": "pytest: simple powerful testing with Python",
           "uvicorn": "The lightning-fast ASGI server.", "pydantic": "Data validation using Python type hints", "flask": "A simple framework for building complex web applications.",
           "django": "A high-level Python web framework that encourages rapid development and clean, pragmatic design.", "requests": "Python HTTP for Humans."}


def _norm_pkg(n):
    return n.strip().lower().replace("_", "-")


def active_venv(sess):
    ve = sess.env.get("VIRTUAL_ENV")
    if ve and sess.vfs.isfile(posixpath.join(ve, "pyvenv.cfg")):
        return ve
    return None


def _env_key(sess, venv=None):
    return venv or f"system:{sess.host_key()}"


def env_pkgs(sess, venv=None):
    venv = venv or active_venv(sess)
    envs = sess.state.setdefault("pip_envs", {})
    key = _env_key(sess, venv)
    if key not in envs:
        envs[key] = {"pip": "22.0.2", "setuptools": "59.6.0"} if venv else {"pip": "22.0.2", "setuptools": "59.6.0", "wheel": "0.37.1"}
    return envs[key]


def site_packages(sess, venv=None):
    venv = venv or active_venv(sess)
    if venv:
        return f"{venv}/lib/python3.10/site-packages"
    return f"{sess.home}/.local/lib/python3.10/site-packages" if sess.host["type"] == "workstation" else "/usr/lib/python3/dist-packages"


def _need_pkg(sess, pkg, cmd):
    if pkg not in env_pkgs(sess):
        hint = "activa el venv (source .venv/bin/activate) o " if not active_venv(sess) and sess.vfs.isdir(posixpath.join(sess.cwd, ".venv")) else ""
        raise Fail(f"Command '{cmd}' not found, but can be installed with:\n  pip install {pkg}\n(pista: {hint}instala las dependencias en tu entorno: pip install -r requirements-dev.txt)", 127)


def _pkg_size(name):
    return (int(sha(name, 6), 16) % 900) + 12


def _parse_req(spec):
    spec = spec.split("#")[0].strip().split(";")[0].strip()
    if not spec:
        return None
    m = re.match(r"([A-Za-z0-9_.\-]+)(\[([\w,\- ]+)\])?\s*(==|>=|<=|~=|!=|>|<)?\s*([\w.\-*]+)?", spec)
    if not m:
        raise Fail(f"ERROR: Invalid requirement: '{spec}'", 1)
    extras = [e.strip() for e in (m.group(3) or "").split(",") if e.strip()]
    return _norm_pkg(m.group(1)), extras, m.group(4), m.group(5)


def _read_requirements(sess, path, seen=None):
    seen = seen or set()
    p = sess.path(path)
    if p in seen:
        return []
    seen.add(p)
    if not sess.vfs.isfile(p):
        raise Fail(f"ERROR: Could not open requirements file: [Errno 2] No such file or directory: '{path}'", 1)
    out = []
    for i, line in enumerate(sess.vfs.read(p).splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith(("-r ", "--requirement ")):
            out += _read_requirements(sess, posixpath.join(posixpath.dirname(p), s.split(None, 1)[1]), seen)
            continue
        if s.startswith("-"):
            continue
        out.append((s, f"-r {posixpath.basename(p)} (line {i})"))
    return out


def _console_scripts(sess, venv, pkgs):
    if not venv:
        return
    for pkg in pkgs:
        tool = CONSOLE_SCRIPTS.get(pkg)
        if tool:
            sess.vfs.write(f"{venv}/bin/{tool}", f"#!{venv}/bin/python\n# (simulador) console script de {pkg}\nVIRTUAL_ENV={venv} {tool} $1 $2 $3 $4 $5 $6 $7 $8 $9\n",
                           owner=_owner(sess), mode="755")


def pip_install(sess, specs, upgrade=False, quiet=False, venv=None):
    venv = venv or active_venv(sess)
    pkgs = env_pkgs(sess, venv)
    out = []
    if not venv and sess.host["type"] == "workstation" and sess.env.get("__SUDO") != "1":
        out.append("Defaulting to user installation because normal site-packages is not writeable")
    to_install = []
    reported = set()
    sp =site_packages(sess, venv).replace(sess.home, "~") if venv is None else posixpath.relpath(site_packages(sess, venv), sess.cwd)
    if not sp.startswith((".", "/", "~")):
        sp = "./" + sp

    def want(name, version, origin, op=None):
        if name not in INDEX:
            raise Fail(join(out + [f"ERROR: Could not find a version that satisfies the requirement {name} (from versions: none)",
                                   f"ERROR: No matching distribution found for {name}"]), 1)
        ver = version if (op == "==" and version) else INDEX[name][0]
        if name in pkgs and not upgrade and (op != "==" or pkgs[name] == ver):
            if name in reported:
                return
            reported.add(name)
            out.append(f"Requirement already satisfied: {name} in {sp} ({pkgs[name]}){f' (from {origin})' if origin else ''}")
            return
        if any(n == name for n, _ in to_install):
            return
        size = _pkg_size(name)
        out.append(f"Collecting {name}{'==' + version if op == '==' and version else ''}{f' (from {origin})' if origin else ''}")
        out.append(f"  Downloading {name.replace('-', '_')}-{ver}-py3-none-any.whl ({size} kB)")
        out.append(f"     ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ {size}.0/{size}.0 kB {random.randint(2, 9)}.{random.randint(0, 9)} MB/s eta 0:00:00")
        to_install.append((name, ver))
        for dep in INDEX[name][1]:
            want(dep, None, name)

    for spec, origin in specs:
        r = _parse_req(spec)
        if not r:
            continue
        name, extras, op, ver = r
        want(name, ver, origin, op)
        for e in extras:
            for dep in EXTRAS.get((name, e), []):
                want(dep, None, f"{name}[{e}]")
    if to_install:
        out.append("Installing collected packages: " + ", ".join(n for n, _ in reversed(to_install)))
        for n, v in to_install:
            pkgs[n] = v
        out.append("Successfully installed " + " ".join(f"{n}-{v}" for n, v in reversed(to_install)))
        _console_scripts(sess, venv, [n for n, _ in to_install])
    sess.save()
    if quiet:
        noisy = [l for l in out if l.startswith(("ERROR", "WARNING"))]
        return join(noisy) if noisy else ""
    return join(out)


@soft_command("pip", "pip3", help="Gestor de paquetes de Python (por venv o usuario)", area=A_DEV,
              usage="pip install -r requirements-dev.txt | pip install fastapi==0.115.6 | pip list | pip freeze | pip show pytest | pip uninstall -y X")
def pip(sess, args, stdin):
    ensure_repos(sess)
    pos, o, _ = parse_flags(args, values={"r": ["-r", "--requirement"], "t": ["--target"], "i": ["-i", "--index-url"], "format": ["--format"]},
                            bools={"U": ["-U", "--upgrade"], "q": ["-q", "--quiet"], "y": ["-y", "--yes"], "user": ["--user"], "V": ["-V", "--version"],
                                   "e": ["-e", "--editable"], "no-cache": ["--no-cache-dir"], "o": ["-o", "--outdated"], "nodeps": ["--no-deps"],
                                   "break": ["--break-system-packages"], "dry": ["--dry-run"]}, cmd="pip")
    venv = active_venv(sess)
    if o["V"] or (pos and pos[0] == "--version"):
        pkgs = env_pkgs(sess)
        return f"pip {pkgs.get('pip', '22.0.2')} from {site_packages(sess)}/pip (python 3.10)"
    if not pos:
        return "\nUsage:\n  pip <command> [options]\n\nCommands:\n  install    Install packages.\n  uninstall  Uninstall packages.\n  freeze     Output installed packages in requirements format.\n  list       List installed packages.\n  show       Show information about installed packages.\n  check      Verify installed packages have compatible dependencies."
    sub, rest = pos[0], pos[1:]
    pkgs = env_pkgs(sess)
    if sub == "install":
        specs = []
        if o["r"]:
            specs += _read_requirements(sess, o["r"])
        if o["e"]:
            root = sess.path(rest[0] if rest else ".")
            pp = posixpath.join(root, "pyproject.toml")
            name = "project"
            if sess.vfs.isfile(pp):
                m = re.search(r'name\s*=\s*"([^"]+)"', sess.vfs.read(pp))
                name = m.group(1) if m else name
            pkgs[_norm_pkg(name)] = "0.0.0"
            sess.save()
            return f"Obtaining file://{root}\n  Installing build dependencies ... done\n  Checking if build backend supports build_editable ... done\nBuilding wheels for collected packages: {name}\nSuccessfully installed {name}-0.0.0"
        specs += [(s, None) for s in rest]
        if not specs:
            raise Fail("ERROR: You must give at least one requirement to install (see \"pip help install\")", 1)
        return pip_install(sess, specs, upgrade=o["U"], quiet=o["q"])
    if sub == "uninstall":
        names = [_norm_pkg(n) for n in rest]
        if o["r"]:
            names += [_parse_req(s)[0] for s, _ in _read_requirements(sess, o["r"])]
        out = []
        for n in names:
            if n not in pkgs:
                out.append(f"WARNING: Skipping {n} as it is not installed.")
                continue
            ver = pkgs.pop(n)
            out += [f"Found existing installation: {n} {ver}", f"Uninstalling {n}-{ver}:", f"  Successfully uninstalled {n}-{ver}"]
            tool = CONSOLE_SCRIPTS.get(n)
            if venv and tool and sess.vfs.isfile(f"{venv}/bin/{tool}"):
                sess.vfs.remove(f"{venv}/bin/{tool}")
        sess.save()
        return join(out)
    if sub == "list":
        rows = sorted(pkgs.items())
        if o["o"]:
            rows = [(n, v) for n, v in rows if n in INDEX and INDEX[n][0] != v]
            return join(["Package    Version Latest Type", "---------- ------- ------ -----"] + [f"{n:<10} {v:<7} {INDEX[n][0]:<6} wheel" for n, v in rows])
        if o["format"] == "json":
            return json.dumps([{"name": n, "version": v} for n, v in rows])
        w = max([7] + [len(n) for n, _ in rows])
        return join([f"{'Package':<{w}} Version", f"{'-' * w} -------"] + [f"{n:<{w}} {v}" for n, v in rows])
    if sub == "freeze":
        return join(f"{n}=={v}" for n, v in sorted(pkgs.items()) if n not in ("pip", "setuptools", "wheel"))
    if sub == "show":
        out = []
        for n in rest:
            n = _norm_pkg(n)
            if n not in pkgs:
                out.append(f"WARNING: Package(s) not found: {n}")
                continue
            req_by = sorted(k for k in pkgs if k in INDEX and n in INDEX[k][1])
            out += [f"Name: {n}", f"Version: {pkgs[n]}", f"Summary: {SUMMARY.get(n, n)}", f"Home-page: https://pypi.org/project/{n}/",
                    "License: MIT", f"Location: {site_packages(sess)}", f"Requires: {', '.join(INDEX.get(n, ('', []))[1])}", f"Required-by: {', '.join(req_by)}", "---"]
        return join(out[:-1] if out and out[-1] == "---" else out)
    if sub == "check":
        missing = [(k, d) for k in pkgs if k in INDEX for d in INDEX[k][1] if d not in pkgs]
        if missing:
            return Result(join(f"{k} {pkgs[k]} requires {d}, which is not installed." for k, d in missing), "", 1)
        return "No broken requirements found."
    if sub in ("cache", "config", "download", "wheel", "index", "inspect"):
        return "(simulador) subcomando aceptado"
    raise Fail(f'ERROR: unknown command "{sub}"', 1)


def make_venv(sess, target, clear=False):
    p = sess.path(target)
    vfs = sess.vfs
    if vfs.exists(p) and not clear and vfs.isfile(posixpath.join(p, "pyvenv.cfg")):
        return ""
    if clear and vfs.exists(p):
        vfs.remove(p, recursive=True)
    for d in ("bin", "include", "lib/python3.10/site-packages"):
        vfs.mkdir(posixpath.join(p, d), parents=True, owner=_owner(sess))
    vfs.write(f"{p}/pyvenv.cfg", f"home = /usr/bin\ninclude-system-site-packages = false\nversion = {PYVER}\n", owner=_owner(sess))
    vfs.write(f"{p}/bin/activate", f"# This file must be used with \"source bin/activate\" *from bash*\n# you cannot run it directly\n"
                                   f"export VIRTUAL_ENV={p}\nexport VIRTUAL_ENV_PROMPT=({posixpath.basename(p)})\n", owner=_owner(sess))
    for tool, cmd in (("python", "python"), ("python3", "python"), ("pip", "pip"), ("pip3", "pip")):
        vfs.write(f"{p}/bin/{tool}", f"#!/bin/sh\n# (simulador) {tool} del venv\nVIRTUAL_ENV={p} {cmd} $1 $2 $3 $4 $5 $6 $7 $8 $9\n", owner=_owner(sess), mode="755")
    envs = sess.state.setdefault("pip_envs", {})
    envs[p] = {"pip": "22.0.2", "setuptools": "59.6.0"}
    sess.save()
    return ""


@soft_command("deactivate", help="Desactiva el entorno virtual de Python activo", area=A_DEV, usage="deactivate")
def deactivate(sess, args, stdin):
    if not sess.env.get("VIRTUAL_ENV"):
        raise Fail("deactivate: command not found", 127)
    sess.env.pop("VIRTUAL_ENV", None)
    sess.env.pop("VIRTUAL_ENV_PROMPT", None)
    sess.save()
    return ""


@soft_command("virtualenv", help="Crea entornos virtuales de Python", area=A_DEV, usage="virtualenv .venv")
def virtualenv(sess, args, stdin):
    if not args:
        raise Fail("usage: virtualenv [--version] [--with-traceback] [-v | -q] [--clear] dest", 2)
    make_venv(sess, args[-1])
    return f"created virtual environment CPython{PYVER}.final.0-64 in 312ms\n  creator CPython3Posix(dest={sess.path(args[-1])}, clear=False, no_vcs_ignore=False, global=False)"


# ====================================================================== ejecución de Python
TEXT_EXT = (".py", ".txt", ".csv", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".md", ".env", ".sql", ".tsv")
SKIP_DIRS = {".venv", "venv", "node_modules", ".git", "__pycache__", ".pytest_cache", "target", "build", "dist", "vendor"}


def collect_files(sess, root, limit=400, maxdepth=6):
    files = {}
    vfs = sess.vfs
    base_depth = root.rstrip("/").count("/")
    for p in vfs.walk(root):
        rel = p[len(root):].strip("/")
        if not rel:
            continue
        parts = rel.split("/")
        if any(seg in SKIP_DIRS for seg in parts[:-1]) or p.count("/") - base_depth > maxdepth:
            continue
        if not p.endswith(TEXT_EXT):
            continue
        if vfs.isfile(p):
            content = vfs.read(p)
            if len(content) < 200_000:
                files[p] = content
        if len(files) >= limit:
            break
    return files


def project_root(sess, start=None, markers=("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini", "requirements.txt", "setup.py")):
    p = start or sess.cwd
    while True:
        if any(sess.vfs.isfile(posixpath.join(p, m)) for m in markers):
            return p
        if p in ("/", "") or p == sess.home:
            return None
        p = posixpath.dirname(p)


def installed_names(sess):
    return list(env_pkgs(sess).keys())


def _apply_writes(sess, writes):
    errs = []
    for path, content in (writes or {}).items():
        try:
            sess.vfs.write(path, content, owner=_owner(sess))
        except Fail as e:
            errs.append(f"FileNotFoundError: [Errno 2] No such file or directory: '{path}'")
    return errs


def run_python_source(sess, code, filename, argv, files=None, paths=None):
    files = dict(files or {})
    files[filename] = code
    req = {"mode": "script", "entry": filename, "files": files, "installed": installed_names(sess), "paths": paths or [sess.cwd],
           "cwd": sess.cwd, "argv": argv, "env": {k: v for k, v in sess.env.items() if not k.startswith("__")}, "pyver": PYVER}
    res = _pysandbox.run(req)
    if "fatal" in res:
        return Result("", res["fatal"], 1)
    errs = _apply_writes(sess, res.get("writes"))
    err = "\n".join(filter(None, [res.get("err", "")] + errs))
    return Result(res.get("out", ""), err, res.get("rc", 0) or (1 if errs else 0))


def _python_banner():
    return f"Python {PYVER} (main, Nov  6 2024, 20:22:13) [GCC 11.4.0] on linux\nType \"help\", \"copyright\", \"credits\" or \"license\" for more information."


def _python_repl(sess):
    import ast
    print(_python_banner())
    history, prev_out = [], ""
    while True:
        try:
            line = sess.readline(">>> ")
        except EOFError:
            break
        if line.strip() in ("exit()", "quit()", "exit", "quit"):
            break
        if not line.strip():
            continue
        block = [line]
        if line.rstrip().endswith(":"):
            while True:
                try:
                    more = sess.readline("... ")
                except EOFError:
                    break
                if not more.strip():
                    break
                block.append(more)
        stmt = "\n".join(block)
        try:
            ast.parse(stmt, mode="eval")
            stmt = f"_r = ({stmt})\nif _r is not None:\n    print(repr(_r))"
        except SyntaxError:
            pass
        prog = "\n".join(history + [stmt])
        r = run_python_source(sess, prog, "<stdin>", [""], paths=[sess.cwd])
        if r.rc == 0:
            history.append(stmt)
            new = r.out[len(prev_out):]
            prev_out = r.out
            if new:
                print(new.rstrip("\n"))
        else:
            print((r.err or "").rstrip("\n"))
    return ""


@soft_command("python3", "python", help="Intérprete de Python 3.10 (scripts del VFS, -c, -m venv/pip/pytest/http.server)", area=A_DEV,
              usage="python3 -V | python3 -c 'print(2**10)' | python3 script.py | python3 -m venv .venv | python3 -m pytest | python manage.py migrate")
def python(sess, args, stdin):
    ensure_repos(sess)
    if not active_venv(sess) and sess.host["type"] == "workstation" and _invoked_name(sess) == "python":
        raise Fail("Command 'python' not found, did you mean:\n  command 'python3' from deb python3\n  command 'python' from deb python-is-python3", 127)
    if not args:
        if stdin.strip():
            return run_python_source(sess, stdin, "<stdin>", ["-"])
        if sess.interactive:
            return _python_repl(sess)
        return ""
    a0 = args[0]
    if a0 in ("-V", "--version"):
        return f"Python {PYVER}"
    if a0 in ("-VV",):
        return f"Python {PYVER} (main, Nov  6 2024, 20:22:13) [GCC 11.4.0]"
    if a0 == "-c":
        if len(args) < 2:
            raise Fail("Argument expected for the -c option", 2)
        return run_python_source(sess, args[1], "<string>", ["-c"] + args[2:], files=collect_files(sess, sess.cwd, limit=100, maxdepth=2))
    if a0 == "-m":
        if len(args) < 2:
            raise Fail("Argument expected for the -m option", 2)
        return python_module(sess, args[1], args[2:], stdin)
    if a0 == "-":
        return run_python_source(sess, stdin, "<stdin>", ["-"])
    if a0.startswith("-") and a0 not in ("-u", "-B", "-O", "-I"):
        raise Fail(f"unknown option {a0}\nusage: python3 [option] ... [-c cmd | -m mod | file | -] [arg] ...", 2)
    if a0.startswith("-"):
        args = args[1:]
    script = sess.path(args[0])
    if not sess.vfs.isfile(script):
        raise Fail(f"python3: can't open file '{script}': [Errno 2] No such file or directory", 2)
    if posixpath.basename(script) == "manage.py":
        return manage_py(sess, posixpath.dirname(script), args[1:])
    if script.endswith("bin/console"):
        raise Fail("(simulador) bin/console es un script PHP: usa 'php bin/console ...'", 1)
    root = project_root(sess, posixpath.dirname(script)) or posixpath.dirname(script)
    files = collect_files(sess, root)
    return run_python_source(sess, sess.vfs.read(script), script, [args[0]] + args[1:], files=files, paths=[posixpath.dirname(script), root])


def _invoked_name(sess):
    # el shell no nos pasa el nombre: lo leemos del último comando registrado en la línea actual
    return sess.env.get("__PYNAME", "python3")


def python_module(sess, mod, rest, stdin):
    if mod == "venv":
        pos = [a for a in rest if not a.startswith("-")]
        if not pos:
            raise Fail("usage: venv [-h] [--system-site-packages] [--symlinks | --copies] [--clear] [--upgrade] [--without-pip] ENV_DIR [ENV_DIR ...]\nvenv: error: the following arguments are required: ENV_DIR", 2)
        for t in pos:
            make_venv(sess, t, clear="--clear" in rest)
        return ""
    if mod in ("pip", "pip3"):
        return pip(sess, rest, stdin)
    if mod == "pytest":
        if "pytest" not in env_pkgs(sess):
            raise Fail(f"{_venv_python(sess)}: No module named pytest", 1)
        return pytest(sess, rest, stdin)
    if mod == "http.server":
        port = next((a for a in rest if a.isdigit()), "8000")
        return f"Serving HTTP on 0.0.0.0 port {port} (http://0.0.0.0:{port}/) ...\n(simulador: el servidor no queda en primer plano)"
    if mod == "json.tool":
        text = sess.vfs.read(sess.path(rest[0])) if rest and not rest[0].startswith("-") else stdin
        try:
            return json.dumps(json.loads(text), indent=4, ensure_ascii=False)
        except ValueError as e:
            raise Fail(f"Expecting value: {e}", 1)
    if mod == "py_compile":
        import ast
        for f in rest:
            p = sess.path(f)
            try:
                ast.parse(sess.vfs.read(p), p)
            except SyntaxError as e:
                return Result("", f'  File "{p}", line {e.lineno}\n    {(e.text or "").strip()}\nSyntaxError: {e.msg}', 1)
        return ""
    if mod == "uvicorn":
        _need_mod(sess, "uvicorn")
        return uvicorn(sess, rest, stdin)
    if mod == "flask":
        _need_mod(sess, "flask")
        return flask(sess, rest, stdin)
    if mod == "django":
        _need_mod(sess, "django")
        return django_admin(sess, rest, stdin)
    if mod in ("ruff", "black", "mypy", "mlflow"):
        _need_mod(sess, mod)
        if mod in COMMANDS:
            return COMMANDS[mod](sess, rest, stdin)
        return ""
    if mod == "unittest":
        return Result("", "(simulador) usa pytest, que también ejecuta tests de unittest", 1)
    raise Fail(f"{_venv_python(sess)}: No module named {mod}", 1)


def _need_mod(sess, pkg):
    if pkg not in env_pkgs(sess):
        raise Fail(f"{_venv_python(sess)}: No module named {pkg}", 1)


def _venv_python(sess):
    ve = active_venv(sess)
    return f"{ve}/bin/python" if ve else "/usr/bin/python3"


# Distinguimos "python" de "python3" registrando un envoltorio por nombre.
def _named(fn, name):
    def wrapper(sess, args, stdin):
        sess.env["__PYNAME"] = name
        try:
            return fn(sess, args, stdin)
        finally:
            sess.env.pop("__PYNAME", None)
    wrapper._names = getattr(fn, "_names", (name,))
    return wrapper


if COMMANDS.get("python") is python:
    COMMANDS["python"] = _named(python, "python")


# ====================================================================== pytest
def _banner(text, ch="="):
    text = f" {text} "
    n = max(0, 80 - len(text))
    return ch * (n // 2) + text + ch * (n - n // 2)


def _testpaths(sess, root):
    pp = posixpath.join(root, "pyproject.toml")
    if sess.vfs.isfile(pp):
        m = re.search(r"testpaths\s*=\s*\[([^\]]*)\]", sess.vfs.read(pp))
        if m:
            return [posixpath.join(root, x.strip().strip("\"'")) for x in m.group(1).split(",") if x.strip()]
    ini = posixpath.join(root, "pytest.ini")
    if sess.vfs.isfile(ini):
        m = re.search(r"testpaths\s*=\s*(.+)", sess.vfs.read(ini))
        if m:
            return [posixpath.join(root, x) for x in m.group(1).split()]
    return [root]


def _is_test_file(p):
    b = posixpath.basename(p)
    return b.endswith(".py") and (b.startswith("test_") or b.endswith("_test.py"))


def discover_tests(sess, root, targets):
    files, select = [], []
    for t in targets:
        path, _, sel = t.partition("::")
        p = sess.path(path)
        if sess.vfs.isdir(p):
            files += [f for f in sess.vfs.walk(p) if _is_test_file(f) and not any(s in f.split("/") for s in SKIP_DIRS)]
        elif sess.vfs.isfile(p):
            files.append(p)
            if sel:
                select.append(posixpath.relpath(p, root) + "::" + sel)
        else:
            raise Fail(f"ERROR: file or directory not found: {t}\n", 4)
    files = sorted(set(files))
    conftests = sorted({posixpath.join(d, "conftest.py") for d in [root] + [posixpath.dirname(f) for f in files]
                        if sess.vfs.isfile(posixpath.join(d, "conftest.py"))})
    return files, conftests, select


def run_pytest_engine(sess, root, targets=None, k=None, x=False, cov=None):
    targets = targets or _testpaths(sess, root)
    files, conftests, select = discover_tests(sess, root, targets)
    req = {"mode": "pytest", "root": root, "files": collect_files(sess, root), "tests": files, "conftests": conftests, "select": select,
           "installed": installed_names(sess), "paths": [root], "cwd": sess.cwd, "k": k, "x": x, "pyver": PYVER,
           "cov_prefix": posixpath.join(root, cov.strip("/")) + ("/" if not cov.endswith(".py") else "") if cov else None,
           "env": {kk: v for kk, v in sess.env.items() if not kk.startswith("__")}}
    for f in files + conftests:
        if f not in req["files"]:
            req["files"][f] = sess.vfs.read(f)
    return _pysandbox.run(req), files


def _pytest_failure_block(files, r, root):
    out = [_banner(r["nodeid"].split("::", 1)[-1], "_"), ""]
    frames = r.get("frames") or []
    for idx, (fname, lineno, func) in enumerate(frames):
        src = files.get(fname, "").splitlines()
        last = idx == len(frames) - 1
        start = lineno - 1
        if idx == 0:
            while start > 0 and not re.match(rf"\s*def {re.escape(func)}\b", src[start]):
                start -= 1
            while start > 0 and src[start - 1].lstrip().startswith("@"):
                start -= 1
        else:
            while start > 0 and not re.match(r"\s*def \w+", src[start]):
                start -= 1
        for i in range(start, lineno):
            line = src[i] if i < len(src) else ""
            out.append((">   " if i == lineno - 1 else "    ") + line)
        if last:
            msg = r.get("msg") or ""
            for l in msg.splitlines() or [""]:
                out.append("E       " + l)
            out += ["", f"{posixpath.relpath(fname, root)}:{lineno}: {r.get('exc')}"]
        else:
            out += ["", f"{posixpath.relpath(fname, root)}:{lineno}: ", "_ " * 40, ""]
    if not frames:
        out += [f"E       {r.get('msg', '')}"]
    return out


def format_pytest(sess, root, res, files_list, quiet=False, verbose=False, cov_missing=False, extra_plugins=(), configfile=None):
    if "fatal" in res:
        return Result("", res["fatal"], 3)
    results = res["results"]
    files = collect_files(sess, root)
    for f in files_list:
        files.setdefault(f, sess.vfs.read(f))
    out = []
    pk = env_pkgs(sess)
    if not quiet:
        out += [_banner("test session starts"), f"platform linux -- Python {PYVER}, pytest-{pk.get('pytest', '8.3.4')}, pluggy-{pk.get('pluggy', '1.5.0')}"]
        if verbose:
            out.append(f"cachedir: .pytest_cache")
        out.append(f"rootdir: {root}")
        if configfile:
            out.append(f"configfile: {configfile}")
        plugins = [f"{p}-{pk[p]}" for p in ("anyio", "pytest-cov", "pytest-asyncio", "pytest-mock") if p in pk]
        if plugins:
            out.append("plugins: " + ", ".join(p.replace("pytest-", "") for p in plugins))
    collect_errors = [r for r in results if r.get("collect")]
    items = [r for r in results if not r.get("collect")]
    if not quiet:
        out.append(f"collected {len(items)} item{'s' if len(items) != 1 else ''}" + (f" / {len(collect_errors)} error{'s' if len(collect_errors) > 1 else ''}" if collect_errors else ""))
        out.append("")
    sym = {"passed": ".", "failed": "F", "error": "E", "skipped": "s", "xfailed": "x", "xpassed": "X"}
    word = {"passed": "PASSED", "failed": "FAILED", "error": "ERROR", "skipped": "SKIPPED", "xfailed": "XFAIL", "xpassed": "XPASS"}
    total = len(items) or 1
    if not collect_errors:
        done = 0
        if verbose:
            for r in items:
                done += 1
                line = f"{r['nodeid']} {word[r['outcome']]}"
                out.append(f"{line:<72} [{int(done * 100 / total):3d}%]")
        elif quiet:
            chars = "".join(sym[r["outcome"]] for r in items)
            out.append(f"{chars:<72} [100%]" if items else "")
        else:
            by_file = []
            for r in items:
                if by_file and by_file[-1][0] == r["file"]:
                    by_file[-1][1].append(r)
                else:
                    by_file.append((r["file"], [r]))
            for f, rs in by_file:
                done += len(rs)
                chars = "".join(sym[r["outcome"]] for r in rs)
                line = chars if quiet else f"{f} {chars}"
                out.append(f"{line:<72} [{int(done * 100 / total):3d}%]")
        out.append("")
    if collect_errors:
        out.append(_banner("ERRORS"))
        for r in collect_errors:
            out.append(_banner(f"ERROR collecting {r['nodeid']}", "_"))
            rep = r.get("repr", "")
            if "ModuleNotFoundError" in rep or "ImportError" in rep:
                out += [f"ImportError while importing test module '{posixpath.join(root, r['nodeid'])}'.",
                        "Hint: make sure your test modules/packages have valid Python names.", "Traceback:"]
            lines = rep.splitlines()
            idx = max([i for i, l in enumerate(lines) if re.match(r"\w+(Error|Exception|Exit)\b", l)] or [len(lines) - 1])
            out += lines[:idx] + ["E   " + l for l in lines[idx:]]
    failed = [r for r in items if r["outcome"] == "failed"]
    if failed:
        out.append(_banner("FAILURES"))
        for r in failed:
            out += _pytest_failure_block(files, r, root)
    cov = res.get("cov")
    if cov is not None:
        out.append(f"\n---------- coverage: platform linux, python {PYVER}-final-0 -----------")
        rows = sorted(cov.items())
        w = max([20] + [len(n) for n, _ in rows])
        hdr = f"{'Name':<{w}}   Stmts   Miss  Cover" + ("   Missing" if cov_missing else "")
        out += [hdr, "-" * len(hdr)]
        ts = tm = 0
        for name, (st, miss, lines) in rows:
            ts, tm = ts + st, tm + miss
            pct = 100 if st == 0 else int(round((st - miss) * 100 / st))
            out.append(f"{name:<{w}}   {st:5d}  {miss:5d}   {pct:3d}%" + (f"   {_ranges(lines)}" if cov_missing else ""))
        out.append("-" * len(hdr))
        out.append(f"{'TOTAL':<{w}}   {ts:5d}  {tm:5d}   {100 if ts == 0 else int(round((ts - tm) * 100 / ts)):3d}%")
        out.append("")
    counts = {}
    for r in items:
        counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
    if collect_errors:
        counts["error"] = counts.get("error", 0) + len(collect_errors)
    summary_lines = [f"FAILED {r['nodeid']} - {(r.get('msg') or '').splitlines()[0] if r.get('msg') else ''}".rstrip(" -") for r in failed]
    summary_lines += [f"ERROR {r['nodeid']}" for r in collect_errors]
    if summary_lines:
        out.append(_banner("short test summary info"))
        out += summary_lines
    if collect_errors:
        out.append(_banner(f"Interrupted: {len(collect_errors)} error{'s' if len(collect_errors) > 1 else ''} during collection", "!"))
    dur = sum(r.get("dur", 0) for r in items) + random.uniform(0.05, 0.3)
    order = ["failed", "passed", "skipped", "xfailed", "xpassed", "error"]
    parts = [f"{counts[k]} {k}" if k != "error" else f"{counts[k]} error{'s' if counts[k] > 1 else ''}" for k in order if counts.get(k)]
    final = (", ".join(parts) or "no tests ran") + f" in {dur:.2f}s"
    out.append(final if quiet else _banner(final))
    rc = 2 if collect_errors else 1 if failed else 5 if not items else 0
    return Result(join(out), "", rc)


def _ranges(lines):
    out, start, prev = [], None, None
    for l in lines:
        if start is None:
            start = prev = l
        elif l == prev + 1:
            prev = l
        else:
            out.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = l
    if start is not None:
        out.append(f"{start}-{prev}" if start != prev else str(start))
    return ", ".join(out)


@soft_command("pytest", "py.test", help="Ejecuta tests de Python (de verdad, en sandbox) con -k, -q, -v, -x y --cov", area=A_DEV,
              usage="pytest | pytest -q | pytest -v tests/test_pricing.py | pytest -k discount | pytest --cov=app --cov-report=term-missing")
def pytest(sess, args, stdin):
    ensure_repos(sess)
    _need_pkg(sess, "pytest", "pytest")
    pos, o, _ = parse_flags(args, values={"k": ["-k"], "tb": ["--tb"], "maxfail": ["--maxfail"], "m": ["-m"], "p": ["-p"], "o": ["-o"]},
                            bools={"q": ["-q", "--quiet"], "v": ["-v", "--verbose"], "x": ["-x", "--exitfirst"], "s": ["-s"], "ra": ["-ra", "-rA"],
                                   "version": ["--version", "-V"], "lf": ["--lf", "--last-failed"], "co": ["--collect-only"], "nocov": ["--no-cov"]},
                            multi={"cov": ["--cov"], "covrep": ["--cov-report"]}, allow_unknown=True, cmd="pytest")
    if o["version"]:
        return f"pytest {env_pkgs(sess)['pytest']}"
    cov_args = [a for a in args if a == "--cov" or a.startswith("--cov")]
    if cov_args and "pytest-cov" not in env_pkgs(sess):
        raise Fail("ERROR: usage: pytest [options] [file_or_dir] [file_or_dir] [...]\npytest: error: unrecognized arguments: " + " ".join(cov_args) +
                   "\n  inifile: None\n  rootdir: " + sess.cwd + "\n(pista: pip install pytest-cov)", 4)
    pos = [p for p in pos if not p.startswith("-")]
    root = project_root(sess, sess.cwd) or sess.cwd
    cov = None
    if o["cov"] and not o["nocov"]:
        cov = o["cov"][0] or "."
    elif "--cov" in args:
        cov = "."
    res, files = run_pytest_engine(sess, root, pos or None, k=o["k"], x=o["x"], cov=cov)
    configfile = next((c for c in ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini") if sess.vfs.isfile(posixpath.join(root, c))), None)
    quiet = o["q"] or "-qq" in args
    return format_pytest(sess, root, res, files, quiet=quiet, verbose=o["v"], cov_missing=any("missing" in r for r in o["covrep"]),
                         configfile=configfile)


# ====================================================================== servidores web (uvicorn / fastapi / flask)
PHRASE = {200: "OK", 201: "Created", 204: "No Content", 307: "Temporary Redirect", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed",
          409: "Conflict", 422: "Unprocessable Entity", 500: "Internal Server Error"}


def load_app(sess, target, app_dir=None):
    base = sess.path(app_dir) if app_dir else sess.cwd
    files = collect_files(sess, base)
    req = {"mode": "app", "target": target, "files": files, "installed": installed_names(sess), "paths": [base], "cwd": sess.cwd, "pyver": PYVER,
           "env": {k: v for k, v in sess.env.items() if not k.startswith("__")}}
    return _pysandbox.run(req)


def _smoke_lines(res, prefix="INFO:     "):
    out = []
    for path, status, body in res.get("smoke", []):
        out.append(f'{prefix}127.0.0.1:{random.randint(40000, 60000)} - "GET {path} HTTP/1.1" {status} {PHRASE.get(status, "")}')
    return out


@soft_command("uvicorn", help="Servidor ASGI (carga de verdad tu app FastAPI y hace un smoke test de los GET)", area=A_DEV,
              usage="uvicorn app.main:app --reload [--host 0.0.0.0] [--port 8000] [--app-dir DIR]")
def uvicorn(sess, args, stdin):
    ensure_repos(sess)
    _need_pkg(sess, "uvicorn", "uvicorn")
    pos, o, _ = parse_flags(args, values={"host": ["--host"], "port": ["--port"], "app-dir": ["--app-dir"], "workers": ["--workers"], "log-level": ["--log-level"]},
                            bools={"reload": ["--reload"], "version": ["--version"], "factory": ["--factory"], "proxy": ["--proxy-headers"]}, cmd="uvicorn")
    if o["version"]:
        return f"Running uvicorn {env_pkgs(sess)['uvicorn']} with CPython {PYVER} on Linux"
    if not pos:
        raise Fail("Usage: uvicorn [OPTIONS] APP\nTry 'uvicorn --help' for help.\n\nError: Missing argument 'APP'.", 2)
    target = pos[0]
    if ":" not in target:
        raise Fail(f'ERROR:    Error loading ASGI app. Import string "{target}" must be in format "<module>:<attribute>".', 1)
    res = load_app(sess, target, o["app-dir"])
    host, port = o["host"] or "127.0.0.1", o["port"] or "8000"
    head = []
    if o["reload"]:
        head += [f"INFO:     Will watch for changes in these directories: ['{sess.cwd}']",
                 f"INFO:     Uvicorn running on http://{host}:{port} (Press CTRL+C to quit)",
                 f"INFO:     Started reloader process [{random.randint(20000, 30000)}] using WatchFiles"]
    if res.get("rc") or "fatal" in res:
        err = res.get("err") or res.get("fatal", "")
        if "No module named" in err and target.split(":")[0] in err:
            err = f'ERROR:    Error loading ASGI app. Could not import module "{target.split(":")[0]}".'
        return Result(join(head), err, 1)
    if not o["reload"]:
        head.append(f"INFO:     Started server process [{random.randint(20000, 30000)}]")
    else:
        head.append(f"INFO:     Started server process [{random.randint(30001, 40000)}]")
    head += ["INFO:     Waiting for application startup.", "INFO:     Application startup complete."]
    if not o["reload"]:
        head.append(f"INFO:     Uvicorn running on http://{host}:{port} (Press CTRL+C to quit)")
    if res.get("out"):
        head.insert(0, res["out"].rstrip("\n"))
    routes = "\n".join(f"  {m:<6} {p:<28} -> {fn}" for m, p, fn in res.get("routes", []))
    tail = ["(simulador) rutas registradas:", routes or "  (ninguna)", "(simulador) smoke test de los GET sin parámetros:"] + _smoke_lines(res)
    tail.append("(simulador) el servidor no queda en primer plano; los tests de la API se ejecutan con pytest + TestClient")
    return join(head + tail)


@soft_command("fastapi", help="FastAPI CLI (fastapi run / fastapi dev)", area=A_DEV, usage="fastapi dev app/main.py | fastapi run app/main.py --port 8000")
def fastapi_cli(sess, args, stdin):
    ensure_repos(sess)
    _need_pkg(sess, "fastapi-cli", "fastapi")
    if not args or args[0] in ("--help", "-h"):
        return " Usage: fastapi [OPTIONS] COMMAND [ARGS]...\n\n Commands:\n   dev   Run a FastAPI app in development mode.\n   run   Run a FastAPI app in production mode."
    if args[0] == "--version":
        return f"FastAPI CLI version: {env_pkgs(sess)['fastapi-cli']}"
    sub = args[0]
    if sub not in ("dev", "run"):
        raise Fail(f"Error: No such command '{sub}'.", 2)
    pos, o, _ = parse_flags(args[1:], values={"port": ["--port"], "host": ["--host"], "app": ["--app"]}, bools={"reload": ["--reload"], "no-reload": ["--no-reload"]}, cmd="fastapi")
    path = pos[0] if pos else next((c for c in ("main.py", "app/main.py", "app.py", "api/main.py") if sess.vfs.isfile(sess.path(c))), None)
    if not path or not sess.vfs.isfile(sess.path(path)):
        raise Fail("Could not find a default file to run, please provide an explicit path", 1)
    abs_p = sess.path(path)
    rel = posixpath.relpath(abs_p, sess.cwd)
    module = rel[:-3].replace("/", ".")
    res = load_app(sess, f"{module}:{o['app'] or 'app'}")
    if res.get("rc") or "fatal" in res:
        return Result("", res.get("err") or res.get("fatal"), 1)
    host = o["host"] or ("127.0.0.1" if sub == "dev" else "0.0.0.0")
    port = o["port"] or "8000"
    out = [f"\n   FastAPI   Starting {'development' if sub == 'dev' else 'production'} server",
           "             Searching for package file structure from directories with __init__.py files",
           f"             Importing from {sess.cwd}", "", f"    module   {rel}", "",
           "      code   Importing the FastAPI app object from the module with the following code:", "",
           f"             from {module} import {o['app'] or 'app'}", "", f"       app   Using import string: {module}:{o['app'] or 'app'}", "",
           f"    server   Server started at http://{host}:{port}", f"    server   Documentation at http://{host}:{port}/docs", ""]
    if sub == "dev":
        out.append("       tip   Running in development mode, for production use: fastapi run\n")
    out += ["      Logs:", "", f"      INFO   Started server process [{random.randint(20000, 30000)}]", "      INFO   Waiting for application startup.",
            "      INFO   Application startup complete."]
    out += _smoke_lines(res, "      INFO   ")
    return join(out)


@soft_command("flask", help="CLI de Flask (run, routes, --version)", area=A_DEV, usage="flask --app app run [--port 5000] | flask routes")
def flask(sess, args, stdin):
    ensure_repos(sess)
    _need_pkg(sess, "flask", "flask")
    pos, o, _ = parse_flags(args, values={"app": ["--app", "-A"], "port": ["--port", "-p"], "host": ["--host", "-h"]},
                            bools={"version": ["--version"], "debug": ["--debug"], "reload": ["--reload"]}, cmd="flask")
    if o["version"]:
        return f"Python {PYVER}\nFlask {env_pkgs(sess)['flask']}\nWerkzeug {env_pkgs(sess).get('werkzeug', '3.1.3')}"
    sub = pos[0] if pos else ""
    appname = o["app"] or sess.env.get("FLASK_APP") or next((c[:-3] for c in ("app.py", "wsgi.py") if sess.vfs.isfile(sess.path(c))), None)
    if sub not in ("run", "routes"):
        return "Usage: flask [OPTIONS] COMMAND [ARGS]...\n\nCommands:\n  routes  Show the routes for the app.\n  run     Run a development server.\n  shell   Run a shell in the app context."
    if not appname:
        raise Fail("Error: Could not locate a Flask application. Use the 'flask --app' option, 'FLASK_APP' environment variable, or a 'wsgi.py' or 'app.py' file in the current directory.", 2)
    mod, _, attr = appname.replace(".py", "").partition(":")
    res = load_app(sess, f"{mod}:{attr or 'app'}")
    if res.get("rc") or "fatal" in res:
        return Result("", res.get("err") or res.get("fatal"), 1)
    if sub == "routes":
        rows = [("static", "GET", "/static/<path:filename>")] + [(fn, m, p) for m, p, fn in res.get("routes", [])]
        return join([f"{'Endpoint':<20} {'Methods':<8} Rule", f"{'-' * 20} {'-' * 8} {'-' * 24}"] + [f"{e:<20} {m:<8} {r}" for e, m, r in rows])
    port = o["port"] or "5000"
    out = [f" * Serving Flask app '{mod}'", f" * Debug mode: {'on' if o['debug'] else 'off'}",
           "WARNING: This is a development server. Do not use it in a production deployment. Use a production WSGI server instead.",
           f" * Running on http://{o['host'] or '127.0.0.1'}:{port}", "Press CTRL+C to quit"]
    for path, status, _ in res.get("smoke", []):
        out.append(f'127.0.0.1 - - [{now().strftime("%d/%b/%Y %H:%M:%S")}] "GET {path} HTTP/1.1" {status} -')
    return join(out)


# ====================================================================== Django
def _django_state(sess, root):
    return sess.state.setdefault("django", {}).setdefault(root, {"migrated": [], "superusers": []})


DJANGO_CORE = ["admin.0001_initial", "admin.0002_logentry_remove_auto_add", "admin.0003_logentry_add_action_flag_choices",
               "auth.0001_initial", "auth.0002_alter_permission_name_max_length", "auth.0012_alter_user_first_name_max_length",
               "contenttypes.0001_initial", "contenttypes.0002_remove_content_type_name", "sessions.0001_initial"]


@soft_command("django-admin", help="Utilidad de administración de Django (startproject, startapp, --version)", area=A_DEV,
              usage="django-admin startproject tienda . | django-admin startapp shop | python manage.py migrate")
def django_admin(sess, args, stdin):
    _need_pkg(sess, "django", "django-admin")
    if not args or args[0] in ("help", "--help"):
        return "Type 'django-admin help <subcommand>' for help on a specific subcommand.\n\nAvailable subcommands:\n\n[django]\n    check\n    makemigrations\n    migrate\n    runserver\n    startapp\n    startproject\n    test"
    if args[0] == "--version":
        return env_pkgs(sess)["django"]
    sub, rest = args[0], args[1:]
    if sub == "startproject":
        if not rest:
            raise Fail("django-admin startproject: error: the following arguments are required: name", 1)
        name = rest[0]
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise Fail(f"CommandError: '{name}' is not a valid project name. Please make sure the name is a valid identifier.", 1)
        target = sess.path(rest[1]) if len(rest) > 1 else sess.path(name)
        if len(rest) == 1 and sess.vfs.exists(target):
            raise Fail(f"CommandError: '{target}' already exists", 1)
        files = {
            "manage.py": f"#!/usr/bin/env python\n\"\"\"Django's command-line utility for administrative tasks.\"\"\"\nimport os\nimport sys\n\n\ndef main():\n"
                         f"    os.environ.setdefault('DJANGO_SETTINGS_MODULE', '{name}.settings')\n    from django.core.management import execute_from_command_line\n"
                         f"    execute_from_command_line(sys.argv)\n\n\nif __name__ == '__main__':\n    main()\n",
            f"{name}/__init__.py": "",
            f"{name}/settings.py": f"from pathlib import Path\n\nBASE_DIR = Path(__file__).resolve().parent.parent\nSECRET_KEY = 'django-insecure-{sha(name, 24)}'\nDEBUG = True\n"
                                   "ALLOWED_HOSTS = []\n\nINSTALLED_APPS = [\n    'django.contrib.admin',\n    'django.contrib.auth',\n    'django.contrib.contenttypes',\n"
                                   "    'django.contrib.sessions',\n    'django.contrib.messages',\n    'django.contrib.staticfiles',\n]\n\n"
                                   f"ROOT_URLCONF = '{name}.urls'\nWSGI_APPLICATION = '{name}.wsgi.application'\n\nDATABASES = {{\n    'default': {{\n"
                                   "        'ENGINE': 'django.db.backends.sqlite3',\n        'NAME': BASE_DIR / 'db.sqlite3',\n    }\n}\n",
            f"{name}/urls.py": "from django.contrib import admin\nfrom django.urls import path\n\nurlpatterns = [\n    path('admin/', admin.site.urls),\n]\n",
            f"{name}/wsgi.py": f"import os\n\nfrom django.core.wsgi import get_wsgi_application\n\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', '{name}.settings')\napplication = get_wsgi_application()\n",
            f"{name}/asgi.py": f"import os\n\nfrom django.core.asgi import get_asgi_application\n\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', '{name}.settings')\napplication = get_asgi_application()\n",
        }
        _write_tree(sess, target, files, ("manage.py",))
        return ""
    if sub == "startapp":
        if not rest:
            raise Fail("django-admin startapp: error: the following arguments are required: name", 1)
        return _startapp(sess, sess.cwd, rest[0])
    root = project_root(sess, markers=("manage.py",))
    if not root:
        raise Fail(f"django.core.exceptions.ImproperlyConfigured: Requested setting INSTALLED_APPS, but settings are not configured. You must either define the environment variable DJANGO_SETTINGS_MODULE or call settings.configure() before accessing settings.", 1)
    return manage_py(sess, root, args)


def _startapp(sess, root, name):
    target = posixpath.join(root, name)
    if sess.vfs.exists(target):
        raise Fail(f"CommandError: '{target}' already exists", 1)
    files = {"__init__.py": "", "admin.py": "from django.contrib import admin\n\n# Register your models here.\n",
             "apps.py": f"from django.apps import AppConfig\n\n\nclass {name.capitalize()}Config(AppConfig):\n    default_auto_field = 'django.db.models.BigAutoField'\n    name = '{name}'\n",
             "models.py": "from django.db import models\n\n# Create your models here.\n", "tests.py": "from django.test import TestCase\n\n# Create your tests here.\n",
             "views.py": "from django.shortcuts import render\n\n# Create your views here.\n", "migrations/__init__.py": ""}
    _write_tree(sess, target, files)
    return ""


def _django_apps(sess, root):
    """Apps locales registradas en INSTALLED_APPS: {app: [modelos]}."""
    m = re.search(r"DJANGO_SETTINGS_MODULE',\s*'([\w.]+)'", sess.vfs.read(posixpath.join(root, "manage.py")))
    settings_mod = m.group(1) if m else ""
    sp = posixpath.join(root, settings_mod.replace(".", "/") + ".py")
    settings = sess.vfs.read(sp) if sess.vfs.isfile(sp) else ""
    out = {}
    for d in sess.vfs.listdir(root):
        mp = posixpath.join(root, d, "models.py")
        if sess.vfs.isfile(mp):
            registered = re.search(rf"['\"]{d}(\.apps\.\w+)?['\"]", settings) is not None
            models = re.findall(r"class\s+(\w+)\(models\.Model\)", sess.vfs.read(mp))
            out[d] = (registered, models)
    return out, settings_mod


def manage_py(sess, root, args):
    _need_pkg(sess, "django", "django-admin")
    st = _django_state(sess, root)
    apps, settings_mod = _django_apps(sess, root)
    sub = args[0] if args else "help"
    rest = args[1:]
    if sub == "check":
        return "System check identified no issues (0 silenced)."
    if sub == "startapp":
        if not rest:
            raise Fail("manage.py startapp: error: the following arguments are required: name", 1)
        return _startapp(sess, root, rest[0])
    if sub == "makemigrations":
        out = []
        for app, (reg, models) in apps.items():
            if not reg or not models:
                continue
            mdir = posixpath.join(root, app, "migrations")
            existing = [f for f in (sess.vfs.listdir(mdir) if sess.vfs.isdir(mdir) else []) if re.match(r"\d{4}_", f)]
            known = set()
            for f in existing:
                known |= set(re.findall(r"name='(\w+)'", sess.vfs.read(posixpath.join(mdir, f))))
            new = [m for m in models if m not in known]
            if not new:
                continue
            num = len(existing) + 1
            fname = f"{num:04d}_initial.py" if num == 1 else f"{num:04d}_{new[0].lower()}.py"
            ops = "".join(f"        migrations.CreateModel(\n            name='{m}',\n            fields=[('id', models.BigAutoField(primary_key=True))],\n        ),\n" for m in new)
            _w(sess, posixpath.join(mdir, fname), f"from django.db import migrations, models\n\n\nclass Migration(migrations.Migration):\n\n    initial = {num == 1}\n\n"
                                                  f"    dependencies = []\n\n    operations = [\n{ops}    ]\n")
            if not sess.vfs.isfile(posixpath.join(mdir, "__init__.py")):
                _w(sess, posixpath.join(mdir, "__init__.py"), "")
            out += [f"Migrations for '{app}':", f"  {app}/migrations/{fname}"] + [f"    + Create model {m}" for m in new]
        if not out:
            unreg = [a for a, (reg, models) in apps.items() if models and not reg]
            hint = f"\n(pista: la app '{unreg[0]}' no está en INSTALLED_APPS de {settings_mod})" if unreg else ""
            return "No changes detected" + hint
        sess.save()
        return join(out)
    pending = list(DJANGO_CORE)
    for app, (reg, _) in apps.items():
        mdir = posixpath.join(root, app, "migrations")
        if reg and sess.vfs.isdir(mdir):
            pending += [f"{app}.{f[:-3]}" for f in sorted(sess.vfs.listdir(mdir)) if re.match(r"\d{4}_.*\.py$", f)]
    unapplied = [m for m in pending if m not in st["migrated"]]
    if sub == "migrate":
        if not unapplied:
            return "Operations to perform:\n  Apply all migrations: " + ", ".join(sorted({m.split('.')[0] for m in pending})) + "\nRunning migrations:\n  No migrations to apply."
        out = ["Operations to perform:", "  Apply all migrations: " + ", ".join(sorted({m.split('.')[0] for m in pending})), "Running migrations:"]
        out += [f"  Applying {m}... OK" for m in unapplied]
        st["migrated"] += unapplied
        if not sess.vfs.exists(posixpath.join(root, "db.sqlite3")):
            _w(sess, posixpath.join(root, "db.sqlite3"), "SQLite format 3 (simulador)\n")
        sess.save()
        return join(out)
    if sub == "showmigrations":
        out = []
        for app in sorted({m.split(".")[0] for m in pending}):
            out.append(app)
            out += [f" [{'X' if m in st['migrated'] else ' '}] {m.split('.', 1)[1]}" for m in pending if m.startswith(app + ".")]
        return join(out)
    if sub == "runserver":
        addr = rest[0] if rest else "127.0.0.1:8000"
        if ":" not in addr:
            addr = f"127.0.0.1:{addr}"
        out = ["Watching for file changes with StatReloader", "Performing system checks...", "", "System check identified no issues (0 silenced)."]
        if unapplied:
            out += ["", f"You have {len(unapplied)} unapplied migration(s). Your project may not work properly until you apply the migrations for app(s): "
                        f"{', '.join(sorted({m.split('.')[0] for m in unapplied}))}.", "Run 'python manage.py migrate' to apply them."]
        out += [now().strftime("%B %d, %Y - %H:%M:%S"), f"Django version {env_pkgs(sess)['django']}, using settings '{settings_mod}'",
                f"Starting development server at http://{addr}/", "Quit the server with CONTROL-C.", "(simulador: el servidor no queda en primer plano)"]
        return join(out)
    if sub == "test":
        n = 0
        for app in apps:
            tp = posixpath.join(root, app, "tests.py")
            if sess.vfs.isfile(tp):
                n += len(re.findall(r"^\s+def test_\w+", sess.vfs.read(tp), re.M))
        return f"Found {n} test(s).\nCreating test database for alias 'default'...\nSystem check identified no issues (0 silenced).\n{'.' * n}\n" \
               f"----------------------------------------------------------------------\nRan {n} test{'s' if n != 1 else ''} in 0.0{random.randint(10, 99)}s\n\n" \
               f"{'OK' if n else 'NO TESTS RAN'}\nDestroying test database for alias 'default'..."
    if sub == "createsuperuser":
        if "--noinput" not in rest and "--no-input" not in rest and not sess.interactive:
            raise Fail("Error: Superuser creation skipped due to not running in a TTY. You can run `manage.py createsuperuser` in your project to create one manually.", 1)
        if "auth.0001_initial" not in st["migrated"]:
            raise Fail("django.db.utils.OperationalError: no such table: auth_user\n(pista: python manage.py migrate)", 1)
        user = next((rest[i + 1] for i, a in enumerate(rest[:-1]) if a == "--username"), sess.env.get("DJANGO_SUPERUSER_USERNAME", "admin"))
        st["superusers"].append(user)
        sess.save()
        return "Superuser created successfully."
    if sub in ("collectstatic",):
        return "\n0 static files copied to '/static', 127 unmodified."
    if sub in ("shell", "dbshell"):
        return "(simulador) shell interactiva de Django no disponible; usa 'python manage.py check' o los tests"
    if sub in ("help", "--help"):
        return django_admin(sess, ["help"], "")
    raise Fail(f"Unknown command: '{sub}'\nType 'manage.py help' for usage.", 1)


# ====================================================================== Java: compilación y traducción de tests
JAVA_KW = {"if", "else", "for", "while", "switch", "return", "new", "throw", "catch", "try", "do", "case", "super", "this", "synchronized"}


def java_lint(text, path):
    """Errores de compilación heurísticos: (línea, mensaje) o None."""
    from .lang import balance
    b = balance(text)
    if b:
        return b[0], "reached end of file while parsing" if "end" in b[1].lower() or "unclosed" in b[1].lower() else "illegal start of expression"
    lines = text.splitlines()
    depth = 0
    for i, raw in enumerate(lines, 1):
        s = re.sub(r"//.*$", "", raw).strip()
        if not s or s.startswith(("*", "/*", "@", "import ", "package ")):
            if s.startswith(("import ", "package ")) and not s.endswith(";"):
                return i, "';' expected"
            depth += s.count("{") - s.count("}")
            continue
        if depth >= 2 and not s.endswith((";", "{", "}", ",", "(", "->", "&&", "||", "+", ")")) and not re.match(r"(case .*|default):$", s):
            nxt = next((l.strip() for l in lines[i:] if l.strip()), "")
            if not nxt.startswith((".", "+", "-", "&&", "||", "?", ":", ")")):
                return i, "';' expected"
        if depth >= 2 and s.endswith(")") and not re.match(r"\}?\s*(else\s+)?(if|for|while|switch|catch)\b", s):
            nxt = next((l.strip() for l in lines[i:] if l.strip()), "")
            if not nxt.startswith(("{", ".", "+", "-", "&&", "||", "?", ":", ")")):
                return i, "';' expected"
        depth += s.count("{") - s.count("}")
    m = re.search(r"public\s+(?:final\s+|abstract\s+)?(?:class|interface|enum|record)\s+(\w+)", text)
    base = posixpath.basename(path)[:-5]
    if m and m.group(1) != base:
        ln = text[:m.start()].count("\n") + 1
        return ln, f"class {m.group(1)} is public, should be declared in a file named {m.group(1)}.java"
    return None


class JavaUnsupported(Exception):
    pass


def _split_statements(body):
    """Divide el cuerpo de un método en ('open', cabecera) / ('close',) / ('stmt', texto) con nº de línea."""
    items, buf, line, q, paren = [], [], 1, None, 0
    start = 1
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\n":
            line += 1
        if q:
            buf.append(ch)
            if ch == "\\":
                buf.append(body[i + 1])
                i += 2
                continue
            if ch == q:
                q = None
            i += 1
            continue
        if body.startswith("//", i):
            j = body.find("\n", i)
            i = j if j >= 0 else len(body)
            continue
        if ch in "\"'":
            q = ch
        if ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
        if not "".join(buf).strip():
            start = line
        if ch == "{" and paren == 0:
            items.append(("open", "".join(buf).strip(), start))
            buf = []
        elif ch == "}" and paren == 0:
            if "".join(buf).strip():
                items.append(("stmt", "".join(buf).strip(), start))
            items.append(("close", "", line))
            buf = []
        elif ch == ";" and paren == 0:
            items.append(("stmt", "".join(buf).strip(), start))
            buf = []
        else:
            buf.append(ch)
        i += 1
    if "".join(buf).strip():
        items.append(("stmt", "".join(buf).strip(), start))
    return items


def _jexpr(e, methods):
    e = e.strip()
    e = re.sub(r"(\d+(?:\.\d+)?)[dDfFlL]\b", r"\1", e)
    e = re.sub(r"\((?:double|float|int|long)\)\s*", "", e)
    e = e.replace("Math.round(", "_jround(").replace("Math.max(", "max(").replace("Math.min(", "min(").replace("Math.abs(", "abs(").replace("Math.floor(", "_jfloor(")
    e = re.sub(r"\b(?:this|[a-zA-Z_]\w*)\.(\w+)\s*\(", lambda m: (m.group(1) + "(") if m.group(1) in methods else m.group(0), e)
    e = re.sub(r"\.equals\(", " == (", e)
    e = e.replace("&&", " and ").replace("||", " or ")
    e = re.sub(r"!(?!=)", " not ", e)
    e = re.sub(r"\btrue\b", "True", e)
    e = re.sub(r"\bfalse\b", "False", e)
    e = re.sub(r"\bnull\b", "None", e)
    e = re.sub(r"'(.)'", r'"\1"', e)
    m = re.fullmatch(r"(.+?)\?(.+):(.+)", e)
    if m and "\"" not in m.group(0):
        e = f"(({m.group(2).strip()}) if ({m.group(1).strip()}) else ({m.group(3).strip()}))"
    for bad in ("new ", "->", "::", "++", "--"):
        if bad in e and not (bad == "->" and e.startswith("lambda")):
            raise JavaUnsupported(bad.strip())
    return e


def _check_symbols(e, methods, ln, path, cls):
    for m in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", e):
        n = m.group(1)
        if n in methods or n in ("_jround", "_jfloor", "max", "min", "abs", "JavaException", "lambda", "assertEquals", "assertTrue", "assertFalse",
                                 "assertThrows", "assertNotNull", "assertNull", "assertNotEquals", "fail", "not", "and", "or", "if", "else", "str", "int", "float"):
            continue
        raise JavaCompileError(path, ln, f"cannot find symbol\n  symbol:   method {n}\n  location: class {cls}")


class JavaCompileError(Exception):
    def __init__(self, path, line, msg):
        super().__init__(msg)
        self.path, self.line, self.msg = path, line, msg


def _translate_body(items, methods, path, cls, py, jmap, base_indent, base_line):
    stack = []  # (índice de cabecera en py, nº de sentencias)
    indent = base_indent
    emitted_any = False
    for kind, text, ln in items:
        jl = base_line + ln - 1
        if kind == "close":
            if stack:
                hidx, count = stack.pop()
                if count == 0:
                    py[hidx] += " pass"
                indent -= 1
            continue
        if stack:
            stack[-1] = (stack[-1][0], stack[-1][1] + 1)
        emitted_any = True
        if kind == "open":
            h = text
            m = re.fullmatch(r"(else\s+)?if\s*\((.*)\)", h, re.S)
            if m:
                cond = _jexpr(m.group(2), methods)
                _check_symbols(cond, methods, jl, path, cls)
                py.append("    " * indent + ("elif " if m.group(1) else "if ") + cond + ":")
            elif h == "else":
                py.append("    " * indent + "else:")
            else:
                kw = (h.split("(")[0].split() or ["{"])[0]
                py.append("    " * indent + f"raise JavaException('UnsupportedOperationException', '(simulador) construcción Java no soportada: {kw}')")
                jmap.append((path, jl))
                py.append("    " * indent + "if False:")
            jmap.append((path, jl))
            stack.append((len(py) - 1, 0))
            indent += 1
            continue
        s = text.strip()
        m = re.fullmatch(r"(else\s+)?if\s*\((.*?)\)\s*(.+)", s, re.S)
        if m and s.count("(") >= 1:
            cond = _jexpr(m.group(2), methods)
            inner = _stmt(m.group(3), methods, jl, path, cls)
            py.append("    " * indent + ("elif " if m.group(1) else "if ") + cond + ": " + inner)
        elif s.startswith("else ") and not s.startswith("else if"):
            py.append("    " * indent + "else: " + _stmt(s[5:], methods, jl, path, cls))
        else:
            py.append("    " * indent + _stmt(s, methods, jl, path, cls))
        jmap.append((path, jl))
    return emitted_any


def _stmt(s, methods, jl, path, cls):
    s = s.strip()
    if s.startswith("return"):
        e = s[6:].strip()
        if not e:
            return "return None"
        e = _jexpr(e, methods)
        _check_symbols(e, methods, jl, path, cls)
        return "return " + e
    m = re.fullmatch(r"throw\s+new\s+(\w+)\s*\((.*)\)", s, re.S)
    if m:
        return f"raise JavaException('{m.group(1)}', {_jexpr(m.group(2), methods) or 'None'})"
    m = re.fullmatch(r"assertThrows\s*\(\s*(\w+)\.class\s*,\s*\(\)\s*->\s*(.+)\)", s, re.S)
    if m:
        e = _jexpr(m.group(2), methods)
        _check_symbols(e, methods, jl, path, cls)
        return f"assertThrows('{m.group(1)}', lambda: {e})"
    m = re.fullmatch(r"(?:final\s+)?[A-Za-z_][\w<>\[\],.?]*\s+([a-zA-Z_]\w*)\s*=\s*(.+)", s, re.S)
    if m and not re.match(r"(return|throw)\b", s):
        e = _jexpr(m.group(2), methods)
        _check_symbols(e, methods, jl, path, cls)
        return f"{m.group(1)} = {e}"
    m = re.fullmatch(r"([a-zA-Z_]\w*)\s*(\+\+|--)", s)
    if m:
        return f"{m.group(1)} {'+' if m.group(2) == '++' else '-'}= 1"
    m = re.fullmatch(r"([a-zA-Z_]\w*)\s*([+\-*/]?=)\s*(.+)", s, re.S)
    if m:
        e = _jexpr(m.group(3), methods)
        _check_symbols(e, methods, jl, path, cls)
        return f"{m.group(1)} {m.group(2)} {e}"
    if re.match(r"System\.out\.print", s):
        return "pass"
    e = _jexpr(s, methods)
    _check_symbols(e, methods, jl, path, cls)
    return e


METHOD_RE = re.compile(r"((?:@\w+(?:\([^)]*\))?\s+)*)(?:(?:public|private|protected|static|final|synchronized)\s+)*([\w<>\[\],.? ]+?)\s+(\w+)\s*\(([^)]*)\)\s*(?:throws [\w, ]+)?\s*\{")


def _java_methods(text):
    """[(anotaciones, tipo, nombre, params, cuerpo, línea_cuerpo, línea_decl)]"""
    out = []
    for m in METHOD_RE.finditer(text):
        if m.group(3) in JAVA_KW or m.group(2).strip() in ("new", "return", "else") or m.group(2).strip().endswith("class"):
            continue
        start = m.end()
        depth, i, q = 1, start, None
        while i < len(text) and depth:
            ch = text[i]
            if q:
                if ch == "\\":
                    i += 1
                elif ch == q:
                    q = None
            elif ch in "\"'":
                q = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            i += 1
        body = text[start:i - 1]
        out.append((m.group(1) or "", m.group(2).strip(), m.group(3), m.group(4), body, text[:start].count("\n") + 1, text[:m.start(3)].count("\n") + 1))
    return out


JAVA_PRELUDE = """class JavaException(Exception):
    def __init__(self, jtype, msg=None):
        self.jtype = jtype
        self.jmsg = msg


def _jround(x):
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def _jfloor(x):
    return float(int(x)) if x >= 0 or x == int(x) else float(int(x) - 1)


def _jfmt(v):
    if v is True:
        return "true"
    if v is False:
        return "false"
    if v is None:
        return "null"
    return str(v)


def assertEquals(expected, actual, delta=None):
    if delta is not None and isinstance(delta, (int, float)) and not isinstance(expected, str):
        ok = abs(expected - actual) <= delta
    else:
        ok = expected == actual
    if not ok:
        raise AssertionError("expected: <" + _jfmt(expected) + "> but was: <" + _jfmt(actual) + ">")


def assertNotEquals(unexpected, actual):
    if unexpected == actual:
        raise AssertionError("expected: not equal but was: <" + _jfmt(actual) + ">")


def assertTrue(v, msg=None):
    if v is not True:
        raise AssertionError((msg + " ==> " if msg else "") + "expected: <true> but was: <false>")


def assertFalse(v, msg=None):
    if v is not False:
        raise AssertionError((msg + " ==> " if msg else "") + "expected: <false> but was: <true>")


def assertNull(v):
    if v is not None:
        raise AssertionError("expected: <null> but was: <" + _jfmt(v) + ">")


def assertNotNull(v):
    if v is None:
        raise AssertionError("expected: not <null>")


def fail(msg=None):
    raise AssertionError(msg or "")


def assertThrows(jtype, fn):
    try:
        fn()
    except JavaException as e:
        if e.jtype != jtype:
            raise AssertionError("Unexpected exception type thrown, expected: <java.lang." + jtype + "> but was: <java.lang." + e.jtype + ">")
        return e
    raise AssertionError("Expected java.lang." + jtype + " to be thrown, but nothing was thrown.")
"""


def java_project(sess, root):
    vfs = sess.vfs
    main = sorted(p for p in vfs.walk(posixpath.join(root, "src/main/java")) if p.endswith(".java")) if vfs.isdir(posixpath.join(root, "src/main/java")) else []
    test = sorted(p for p in vfs.walk(posixpath.join(root, "src/test/java")) if p.endswith(".java")) if vfs.isdir(posixpath.join(root, "src/test/java")) else []
    return main, test


def java_compile(sess, paths):
    errs = []
    for p in paths:
        r = java_lint(sess.vfs.read(p), p)
        if r:
            errs.append((p, r[0], r[1]))
    return errs


def java_run_tests(sess, root, only=None):
    """Devuelve (errores_compilación, resultados por clase). resultados: {clase: [(método, estado, mensaje, línea)]}."""
    main, test = java_project(sess, root)
    errs = java_compile(sess, main + test)
    if errs:
        return errs, {}
    methods = {}
    srcs = {p: sess.vfs.read(p) for p in main}
    for p, text in srcs.items():
        for ann, typ, name, params, body, bline, dline in _java_methods(text):
            if typ not in ("class",):
                methods.setdefault(name, (p, ann, typ, params, body, bline, dline))
    py, jmap = [], []
    for line in JAVA_PRELUDE.splitlines():
        py.append(line)
        jmap.append((None, 0))
    names = set(methods)
    for p, text in srcs.items():
        for m in re.finditer(r"static\s+final\s+[\w<>]+\s+([A-Z_][A-Z0-9_]*)\s*=\s*([^;]+);", text):
            py.append(f"{m.group(1)} = {_jexpr(m.group(2), names)}")
            jmap.append((p, text[:m.start()].count("\n") + 1))
    try:
        for name, (p, ann, typ, params, body, bline, dline) in methods.items():
            pnames = [x.strip().split()[-1] for x in params.split(",") if x.strip()]
            if name == "main":
                continue
            cls = posixpath.basename(p)[:-5]
            py.append(f"def {name}({', '.join(pnames)}):")
            jmap.append((p, dline))
            hidx = len(py) - 1
            try:
                any_ = _translate_body(_split_statements(body), names, p, cls, py, jmap, 1, bline)
            except JavaUnsupported as e:
                del py[hidx + 1:]
                del jmap[hidx + 1:]
                py.append(f"    raise JavaException('UnsupportedOperationException', '(simulador) construcción Java no soportada en {name}: {e}')")
                jmap.append((p, dline))
                any_ = True
            if not any_:
                py[hidx] += " pass"
    except JavaCompileError as e:
        return [(e.path, e.line, e.msg)], {}
    svc = "\n".join(py) + "\n"
    files = {"/__java/jsvc.py": svc}
    maps = {"/__java/jsvc.py": jmap}
    tests = []
    for p in test:
        text = sess.vfs.read(p)
        cls = posixpath.basename(p)[:-5]
        if only and cls not in only and not any(o.split("#")[0] == cls for o in only):
            continue
        tpy, tmap = ["from jsvc import *", "from jsvc import _jround, _jfloor"], [(None, 0), (None, 0)]
        try:
            for ann, typ, name, params, body, bline, dline in _java_methods(text):
                if "@Test" not in ann:
                    continue
                if only and any("#" in o for o in only) and not any(o == f"{cls}#{name}" for o in only):
                    continue
                tpy.append(f"def test_{name}():")
                tmap.append((p, dline))
                hidx = len(tpy) - 1
                try:
                    any_ = _translate_body(_split_statements(body), names, p, cls, tpy, tmap, 1, bline)
                except JavaUnsupported as e:
                    del tpy[hidx + 1:]
                    del tmap[hidx + 1:]
                    tpy.append(f"    raise JavaException('UnsupportedOperationException', '(simulador) construcción Java no soportada: {e}')")
                    tmap.append((p, dline))
                    any_ = True
                if not any_:
                    tpy[hidx] += " pass"
        except JavaCompileError as e:
            return [(e.path, e.line, e.msg)], {}
        fname = f"/__java/test_{cls}.py"
        files[fname] = "\n".join(tpy) + "\n"
        maps[fname] = tmap
        tests.append((fname, p, cls))
    if not tests:
        return [], {}
    req = {"mode": "pytest", "root": "/__java", "files": files, "tests": [t[0] for t in tests], "conftests": [], "installed": [], "paths": ["/__java"],
           "cwd": root, "pyver": PYVER}
    res = _pysandbox.run(req)
    if "fatal" in res:
        return [(test[0], 1, res["fatal"])], {}
    out = {}
    pkg_of = {}
    for fname, jp, cls in tests:
        m = re.search(r"^package\s+([\w.]+);", sess.vfs.read(jp), re.M)
        pkg_of[cls] = (m.group(1) + "." if m else "") + cls
        out[pkg_of[cls]] = []
    for r in res.get("results", []):
        fname = "/__java/" + r["file"]
        cls = r["file"][5:-3]
        fq = pkg_of.get(cls, cls)
        if r.get("collect"):
            out.setdefault(fq, []).append(("initializationError", "error", r.get("repr", "").splitlines()[-1] if r.get("repr") else "", 0))
            continue
        meth = r["nodeid"].split("::")[-1][5:]
        line = 0
        frames = r.get("frames") or []
        for f, ln, _ in reversed(frames):
            if f == fname:
                mp = maps[fname]
                line = mp[ln - 1][1] if 0 < ln <= len(mp) else 0
                break
        msg = r.get("msg") or ""
        state = r["outcome"]
        if state == "failed" and not r.get("is_assert"):
            state = "error"
            mm = re.match(r"JavaException:\s*\('(\w+)',\s*(?:'(.*)'|None)\)", msg)
            if mm:
                msg = f"java.lang.{mm.group(1)}" + (f": {mm.group(2)}" if mm.group(2) else "")
            elif msg.startswith("ZeroDivisionError"):
                msg = "java.lang.ArithmeticException: / by zero"
            elif msg.startswith(("TypeError", "NameError")):
                msg = "java.lang.RuntimeException: (simulador) " + msg
        out[fq].append((meth, state, msg, line))
    return [], out


def _compile_error_lines(errs, prefix="[ERROR] "):
    out = []
    for p, ln, msg in errs:
        first, *rest = msg.split("\n")
        out.append(f"{prefix}{p}:[{ln},{9}] {first}")
        out += [f"{prefix}{r}" for r in rest]
    return out


# ====================================================================== java / javac
def _main_println(text):
    """Simula la salida de main(): System.out.println con literales y variables sencillas."""
    m = re.search(r"static\s+void\s+main\s*\([^)]*\)\s*\{", text)
    if not m:
        return None
    body = [b for a, t, n, p, b, bl, dl in _java_methods(text) if n == "main"]
    body = body[0] if body else ""
    vars_, out = {}, []
    for stmt in re.split(r";\s*", body):
        s = stmt.strip()
        dm = re.fullmatch(r"(?:final\s+)?(?:var|String|int|long|double|boolean)\s+(\w+)\s*=\s*(.+)", s, re.S)
        if dm:
            vars_[dm.group(1)] = _simple_eval(dm.group(2), vars_)
            continue
        pm = re.fullmatch(r"System\.out\.(println|print)\s*\((.*)\)", s, re.S)
        if pm:
            v = _simple_eval(pm.group(2), vars_) if pm.group(2).strip() else ""
            out.append(str(v) + ("\n" if pm.group(1) == "println" else ""))
    return "".join(out)


def _simple_eval(expr, vars_):
    from .lang import _split_top
    parts, buf, q, depth = [], "", None, 0
    for ch in expr:
        if q:
            buf += ch
            if ch == q:
                q = None
            continue
        if ch in "\"'":
            q = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "+" and depth == 0:
            parts.append(buf)
            buf = ""
            continue
        buf += ch
    parts.append(buf)
    vals = []
    for p in parts:
        p = p.strip()
        if re.fullmatch(r'"(.*)"', p, re.S) or re.fullmatch(r"'(.*)'", p, re.S):
            vals.append(p[1:-1].replace("\\n", "\n").replace('\\"', '"'))
        elif re.fullmatch(r"-?\d+", p):
            vals.append(int(p))
        elif re.fullmatch(r"-?\d+\.\d*", p):
            vals.append(float(p))
        elif p in vars_:
            vals.append(vars_[p])
        elif p in ("true", "false"):
            vals.append(p)
        else:
            vals.append(p)
    if all(isinstance(v, (int, float)) for v in vals):
        return sum(vals)
    return "".join(str(v) for v in vals)


def _abbr(cls):
    parts = cls.split(".")
    return ".".join([p[0] for p in parts[:-1]] + parts[-1:])


@soft_command("java", help="Máquina virtual Java (OpenJDK 17): -version, java Clase, java Fichero.java, java -jar app.jar", area=A_LANG,
              usage="java -version | java -jar target/orders-service-1.4.0.jar | java Main | java Hello.java")
def java(sess, args, stdin):
    ensure_repos(sess)
    if not args:
        raise Fail("Usage: java [options] <mainclass> [args...]\n           (to execute a class)\n   or  java [options] -jar <jarfile> [args...]\n           (to execute a jar file)", 1)
    if args[0] in ("-version", "--version"):
        txt = f'openjdk version "{JAVAVER}" 2024-10-15\nOpenJDK Runtime Environment Temurin-{JAVAVER}+11 (build {JAVAVER}+11)\nOpenJDK 64-Bit Server VM Temurin-{JAVAVER}+11 (build {JAVAVER}+11, mixed mode, sharing)'
        return Result("", txt, 0) if args[0] == "-version" else txt
    pos, o, _ = parse_flags(args, values={"cp": ["-cp", "-classpath", "--class-path"], "jar": ["-jar"]}, bools={}, allow_unknown=True, cmd="java")
    pos = [p for p in pos if not p.startswith("-D") and not p.startswith("-X")]
    if o["jar"]:
        jp = sess.path(o["jar"])
        if not sess.vfs.isfile(jp):
            raise Fail(f"Error: Unable to access jarfile {o['jar']}", 1)
        content = sess.vfs.read(jp)
        if "spring-boot" not in content:
            return content.split("MAIN-OUTPUT:", 1)[1] if "MAIN-OUTPUT:" in content else ""
        meta = dict(l.split(": ", 1) for l in content.splitlines() if ": " in l)
        endpoints = meta.get("Endpoints", "").split(",") if meta.get("Endpoints") else []
        pid = random.randint(20000, 40000)
        ts = now().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        lines = ["", "  .   ____          _            __ _ _", " /\\\\ / ___'_ __ _ _(_)_ __  __ _ \\ \\ \\ \\", "( ( )\\___ | '_ | '_| | '_ \\/ _` | \\ \\ \\ \\",
                 " \\\\/  ___)| |_)| | | | | || (_| |  ) ) ) )", "  '  |____| .__|_| |_|_| |_\\__, | / / / /", " =========|_|==============|___/=/_/_/_/", "",
                 " :: Spring Boot ::                (v3.3.5)", "",
                 f"{ts}  INFO {pid} --- [           main] {_abbr(meta.get('Start-Class', 'Application')):<40}: Starting {meta.get('Start-Class', 'Application')} v{meta.get('Version', '1.0')} using Java {JAVAVER} with PID {pid}",
                 f"{ts}  INFO {pid} --- [           main] o.s.b.w.embedded.tomcat.TomcatWebServer  : Tomcat initialized with port 8080 (http)",
                 f"{ts}  INFO {pid} --- [           main] o.s.b.w.embedded.tomcat.TomcatWebServer  : Tomcat started on port 8080 (http) with context path '/'",
                 f"{ts}  INFO {pid} --- [           main] {_abbr(meta.get('Start-Class', 'Application')):<40}: Started {meta.get('Start-Class', 'Application').split('.')[-1]} in {random.uniform(1.5, 3.5):.3f} seconds (process running for {random.uniform(2, 4):.3f})"]
        if endpoints:
            lines.append("(simulador) endpoints: " + ", ".join(endpoints))
        lines.append("(simulador: la aplicación no queda en primer plano)")
        return join(lines)
    if not pos:
        raise Fail("Error: -jar requires jar file specification", 1)
    target = pos[0]
    if target.endswith(".java"):
        p = sess.path(target)
        if not sess.vfs.isfile(p):
            raise Fail(f"error: file not found: {target}", 1)
        text = sess.vfs.read(p)
        err = java_lint(text, p)
        if err and "should be declared" not in err[1]:
            return Result("", f"{target}:{err[0]}: error: {err[1]}\n1 error\nerror: compilation failed", 1)
        return _main_println(text) or ""
    cp = (o["cp"] or ".").split(":")
    cls = target.replace(".", "/")
    for d in cp:
        cf = sess.path(posixpath.join(d, cls + ".class"))
        if sess.vfs.isfile(cf):
            content = sess.vfs.read(cf)
            src = content.split("SOURCE:\n", 1)[1] if "SOURCE:\n" in content else ""
            out = _main_println(src)
            if out is None:
                raise Fail(f"Error: Main method not found in class {target}, please define the main method as:\n   public static void main(String[] args)", 1)
            return out
    raise Fail(f"Error: Could not find or load main class {target}\nCaused by: java.lang.ClassNotFoundException: {target}", 1)


@soft_command("javac", help="Compilador de Java (detección de errores de sintaxis y nombre de clase)", area=A_LANG, usage="javac Main.java | javac -d out src/*.java")
def javac(sess, args, stdin):
    if args and args[0] in ("-version", "--version"):
        return f"javac {JAVAVER}"
    pos, o, _ = parse_flags(args, values={"d": ["-d"], "cp": ["-cp", "-classpath"], "release": ["--release"]}, bools={"Xlint": ["-Xlint"]}, allow_unknown=True, cmd="javac")
    srcs = [p for p in pos if p.endswith(".java")]
    if not srcs:
        raise Fail("error: no source files", 2)
    errs = []
    for s in srcs:
        p = sess.path(s)
        if not sess.vfs.isfile(p):
            raise Fail(f"error: file not found: {s}\nUsage: javac <options> <source files>", 2)
        text = sess.vfs.read(p)
        r = java_lint(text, p)
        if r:
            line = text.splitlines()[r[0] - 1] if r[0] - 1 < len(text.splitlines()) else ""
            errs.append(f"{s}:{r[0]}: error: {r[1]}\n{line}\n{' ' * (len(line) - len(line.lstrip()))}^")
    if errs:
        return Result("", join(errs) + f"{len(errs)} error{'s' if len(errs) > 1 else ''}", 1)
    for s in srcs:
        p = sess.path(s)
        text = sess.vfs.read(p)
        pkg = re.search(r"^package\s+([\w.]+);", text, re.M)
        for m in re.finditer(r"(?:class|interface|enum|record)\s+(\w+)", text):
            if o["d"]:
                out_dir = posixpath.join(sess.path(o["d"]), *(pkg.group(1).split(".") if pkg else []))
            else:
                out_dir = posixpath.dirname(p)
            _w(sess, posixpath.join(out_dir, m.group(1) + ".class"), f"CAFEBABE (simulador: bytecode de {m.group(1)})\nSOURCE:\n{text}")
    return ""


# ====================================================================== Maven / Gradle
def _pom(sess, root):
    text = sess.vfs.read(posixpath.join(root, "pom.xml"))
    t = re.sub(r"<parent>.*?</parent>", "", text, flags=re.S)
    t = re.sub(r"<dependencies>.*?</dependencies>", "", t, flags=re.S)
    g = re.search(r"<groupId>([^<]+)</groupId>", t)
    a = re.search(r"<artifactId>([^<]+)</artifactId>", t)
    v = re.search(r"<version>([^<]+)</version>", t)
    if not a:
        raise Fail(f"[ERROR] Non-parseable POM {root}/pom.xml: missing artifactId", 1)
    return (g.group(1) if g else "com.example"), a.group(1), (v.group(1) if v else "0.0.1-SNAPSHOT"), "spring-boot" in text


def _jar_content(sess, root, art, ver, spring, main):
    endpoints = []
    for p in main:
        text = sess.vfs.read(p)
        base = re.search(r"@RequestMapping\(\"([^\"]*)\"\)", text)
        for m in re.finditer(r"@(Get|Post|Put|Delete|Patch)Mapping\((?:value\s*=\s*)?\"([^\"]*)\"\)", text):
            endpoints.append(f"{m.group(1).upper()} {(base.group(1) if base else '')}{m.group(2)}")
    start = "Application"
    for p in main:
        if "@SpringBootApplication" in sess.vfs.read(p):
            pkg = re.search(r"^package\s+([\w.]+);", sess.vfs.read(p), re.M)
            start = (pkg.group(1) + "." if pkg else "") + posixpath.basename(p)[:-5]
    return (f"PK (simulador: jar ejecutable)\nManifest-Version: 1.0\nMain-Class: org.springframework.boot.loader.launch.JarLauncher\nStart-Class: {start}\n"
            f"Implementation-Title: {art}\nVersion: {ver}\n" + ("Spring-Boot-Version: 3.3.5\nspring-boot: yes\n" if spring else "") +
            (f"Endpoints: {','.join(endpoints)}\n" if endpoints else ""))


MVN_PHASES = ["validate", "compile", "test-compile", "test", "package", "verify", "install", "deploy"]


@soft_command("mvn", help="Apache Maven (clean, compile, test, package, install, dependency:tree) con tests JUnit ejecutados", area=A_LANG,
              usage="mvn -q test | mvn clean package -DskipTests | mvn test -Dtest=OrderServiceTest | mvn dependency:tree | ./mvnw verify")
def mvn(sess, args, stdin):
    ensure_repos(sess)
    pos, o, _ = parse_flags(args, values={"f": ["-f", "--file"], "P": ["-P"], "pl": ["-pl"], "T": ["-T"], "s": ["-s"]},
                            bools={"q": ["-q", "--quiet"], "B": ["-B", "--batch-mode"], "v": ["-v", "--version"], "o": ["-o", "--offline"],
                                   "U": ["-U"], "e": ["-e"], "X": ["-X"], "ntp": ["-ntp", "--no-transfer-progress"]}, allow_unknown=True, cmd="mvn")
    if o["v"]:
        return f"Apache Maven 3.9.9 (8e8579a9e76f7d015ee5ec7bfcdc97d260186937)\nMaven home: /opt/maven\nJava version: {JAVAVER}, vendor: Eclipse Adoptium, runtime: /usr/lib/jvm/temurin-17-jdk-amd64\nDefault locale: es_ES, platform encoding: UTF-8\nOS name: \"linux\", version: \"6.5.0-41-generic\", arch: \"amd64\", family: \"unix\""
    props = {a[2:].split("=", 1)[0]: (a.split("=", 1)[1] if "=" in a else "true") for a in pos if a.startswith("-D")}
    goals = [g for g in pos if not g.startswith("-")]
    root = sess.path(posixpath.dirname(o["f"])) if o["f"] else (project_root(sess, markers=("pom.xml",)) or None)
    if not goals:
        raise Fail("[ERROR] No goals have been specified for this build. You must specify a valid lifecycle phase or a goal in the format <plugin-prefix>:<goal> "
                   "or <plugin-group-id>:<plugin-artifact-id>[:<plugin-version>]:<goal>. Available lifecycle phases are: validate, initialize, ..., install, deploy, "
                   "pre-clean, clean, post-clean. -> [Help 1]", 1)
    if not root or not sess.vfs.isfile(posixpath.join(root, "pom.xml")):
        raise Fail(f"[ERROR] The goal you specified requires a project to execute but there is no POM in this directory ({sess.cwd}). Please verify you invoked Maven from the correct directory. -> [Help 1]", 1)
    g, art, ver, spring = _pom(sess, root)
    q = o["q"]
    out = []
    info = (lambda s: None) if q else (lambda s: out.append(f"[INFO] {s}"))
    info("Scanning for projects...")
    m2 = f"{sess.home}/.m2/repository"
    if sess.host["type"] == "workstation" and not sess.wvfs().isdir(m2) and not q:
        out += [f"Downloading from central: https://repo.maven.apache.org/maven2/org/springframework/boot/spring-boot-starter-parent/3.3.5/spring-boot-starter-parent-3.3.5.pom",
                f"Downloaded from central: https://repo.maven.apache.org/maven2/org/springframework/boot/spring-boot-starter-parent/3.3.5/spring-boot-starter-parent-3.3.5.pom (13 kB at 98 kB/s)"]
    if sess.host["type"] == "workstation":
        sess.wvfs().mkdir(m2, parents=True, owner=sess.username)
    info("")
    info(f"{'-' * 22}< {g}:{art} >{'-' * 22}")
    info(f"Building {art} {ver}")
    info("  from pom.xml")
    info(f"{'-' * 32}[ jar ]{'-' * 33}")
    t0 = random.uniform(1.8, 4.5)
    main, test = java_project(sess, root)
    target = posixpath.join(root, "target")

    def footer(ok):
        if ok:
            info("-" * 72)
            info("BUILD SUCCESS")
        else:
            out.append("[INFO] " + "-" * 72)
            out.append("[INFO] BUILD FAILURE")
        if not q or not ok:
            out.extend(["[INFO] " + "-" * 72, f"[INFO] Total time:  {t0:.3f} s", f"[INFO] Finished at: {now().strftime('%Y-%m-%dT%H:%M:%SZ')}", "[INFO] " + "-" * 72])

    for goal in goals:
        if goal == "clean":
            info("")
            info(f"--- clean:3.3.2:clean (default-clean) @ {art} ---")
            if sess.vfs.exists(target):
                info(f"Deleting {target}")
                sess.vfs.remove(target, recursive=True)
            continue
        if goal == "dependency:tree":
            info("")
            info(f"--- dependency:3.7.1:tree (default-cli) @ {art} ---")
            info(f"{g}:{art}:jar:{ver}")
            info("+- org.springframework.boot:spring-boot-starter-web:jar:3.3.5:compile")
            info("|  +- org.springframework:spring-webmvc:jar:6.1.14:compile")
            info("|  \\- org.springframework.boot:spring-boot-starter-tomcat:jar:3.3.5:compile")
            info("\\- org.springframework.boot:spring-boot-starter-test:jar:3.3.5:test")
            info("   \\- org.junit.jupiter:junit-jupiter:jar:5.10.5:test")
            continue
        if goal in ("spring-boot:run",):
            goal = "package"
            props["skipTests"] = "true"
            spring_run = True
        else:
            spring_run = False
        if goal not in MVN_PHASES:
            raise Fail(f"[ERROR] Unknown lifecycle phase \"{goal}\". You must specify a valid lifecycle phase or a goal in the format <plugin-prefix>:<goal>. -> [Help 1]", 1)
        upto = MVN_PHASES.index(goal)
        if upto >= 1:
            info("")
            info(f"--- resources:3.3.1:resources (default-resources) @ {art} ---")
            info(f"--- compiler:3.13.0:compile (default-compile) @ {art} ---")
            errs = java_compile(sess, main)
            if errs:
                out += ["[INFO] -------------------------------------------------------------", "[ERROR] COMPILATION ERROR : ",
                        "[INFO] -------------------------------------------------------------"] + _compile_error_lines(errs) + [f"[INFO] {len(errs)} error", "[INFO] -------------------------------------------------------------"]
                footer(False)
                out += [f"[ERROR] Failed to execute goal org.apache.maven.plugins:maven-compiler-plugin:3.13.0:compile (default-compile) on project {art}: Compilation failure",
                        ] + _compile_error_lines(errs) + ["[ERROR] -> [Help 1]"]
                return Result(join(out), "", 1)
            info("Recompiling the module because of changed source code.")
            info(f"Compiling {len(main)} source files with javac [debug parameters release 17] to target/classes")
            for p in main:
                rel = p.split("src/main/java/", 1)[1][:-5]
                sess.vfs.write(f"{target}/classes/{rel}.class", f"CAFEBABE (simulador)\nSOURCE:\n{sess.vfs.read(p)}", owner=_owner(sess), make_parents=True)
        if upto >= 2:
            info(f"--- compiler:3.13.0:testCompile (default-testCompile) @ {art} ---")
            errs = java_compile(sess, test)
            if errs:
                out += ["[ERROR] COMPILATION ERROR : "] + _compile_error_lines(errs)
                footer(False)
                out.append(f"[ERROR] Failed to execute goal org.apache.maven.plugins:maven-compiler-plugin:3.13.0:testCompile (default-testCompile) on project {art}: Compilation failure")
                return Result(join(out), "", 1)
            info(f"Compiling {len(test)} source file with javac [debug parameters release 17] to target/test-classes")
        if upto >= 3:
            info("")
            info(f"--- surefire:3.5.2:test (default-test) @ {art} ---")
            if props.get("skipTests") == "true" or props.get("maven.test.skip") == "true":
                info("Tests are skipped.")
            else:
                only = props.get("test", "").split(",") if props.get("test") else None
                errs, results = java_run_tests(sess, root, only)
                if errs:
                    out += ["[ERROR] COMPILATION ERROR : "] + _compile_error_lines(errs)
                    footer(False)
                    out.append(f"[ERROR] Failed to execute goal org.apache.maven.plugins:maven-compiler-plugin:3.13.0:testCompile (default-testCompile) on project {art}: Compilation failure")
                    return Result(join(out), "", 1)
                ok = _surefire(out, results, q, sess, target)
                if not ok:
                    footer(False)
                    out.append(f"[ERROR] Failed to execute goal org.apache.maven.plugins:maven-surefire-plugin:3.5.2:test (default-test) on project {art}: There are test failures.")
                    out.append(f"[ERROR] ")
                    out.append(f"[ERROR] Please refer to {target}/surefire-reports for the individual test results.")
                    return Result(join(out), "", 1)
        if upto >= 4:
            info("")
            info(f"--- jar:3.4.1:jar (default-jar) @ {art} ---")
            jar = f"{target}/{art}-{ver}.jar"
            info(f"Building jar: {jar}")
            if spring:
                info(f"--- spring-boot:3.3.5:repackage (repackage) @ {art} ---")
                info("Replacing main artifact with repackaged archive, adding nested dependencies in BOOT-INF/.")
            sess.vfs.write(jar, _jar_content(sess, root, art, ver, spring, main), owner=_owner(sess), make_parents=True)
        if upto >= 6:
            info(f"--- install:3.1.3:install (default-install) @ {art} ---")
            info(f"Installing {root}/pom.xml to {m2}/{g.replace('.', '/')}/{art}/{ver}/{art}-{ver}.pom")
        if spring_run:
            footer(True)
            r = java(sess, ["-jar", f"{target}/{art}-{ver}.jar"], "")
            return join(out) + "\n" + r
    footer(True)
    return join(out)


def _surefire(out, results, q, sess, target):
    tot = {"run": 0, "fail": 0, "err": 0}
    failures, errors = [], []
    if not q:
        out += ["[INFO] ", "[INFO] -------------------------------------------------------", "[INFO]  T E S T S", "[INFO] -------------------------------------------------------"]
    for cls, rs in results.items():
        short = cls.split(".")[-1]
        nf = sum(1 for r in rs if r[1] == "failed")
        ne = sum(1 for r in rs if r[1] == "error")
        el = random.uniform(0.02, 0.2)
        if not q:
            out.append(f"[INFO] Running {cls}")
        tag = "[ERROR]" if nf or ne else "[INFO]"
        if not q or nf or ne:
            out.append(f"{tag} Tests run: {len(rs)}, Failures: {nf}, Errors: {ne}, Skipped: 0, Time elapsed: {el:.3f} s" + (f" <<< FAILURE! -- in {cls}" if nf or ne else f" -- in {cls}"))
        for meth, state, msg, line in rs:
            if state in ("failed", "error"):
                kind = "FAILURE" if state == "failed" else "ERROR"
                exc = "org.opentest4j.AssertionFailedError: " + msg if state == "failed" else msg
                out += [f"[ERROR] {cls}.{meth} -- Time elapsed: 0.00{random.randint(1, 9)} s <<< {kind}!", exc, f"\tat {cls}.{meth}({short}.java:{line})", ""]
                (failures if state == "failed" else errors).append(f"[ERROR]   {short}.{meth}:{line} {msg.split(chr(10))[0]}")
        tot["run"] += len(rs)
        tot["fail"] += nf
        tot["err"] += ne
        rep = f"<testsuite name=\"{cls}\" tests=\"{len(rs)}\" failures=\"{nf}\" errors=\"{ne}\">\n" + "".join(
            f"  <testcase name=\"{m}\" classname=\"{cls}\">" + (f"<failure message=\"{msg}\"/>" if s != "passed" else "") + "</testcase>\n" for m, s, msg, _ in rs) + "</testsuite>\n"
        sess.vfs.write(f"{target}/surefire-reports/TEST-{cls}.xml", rep, owner=_owner(sess), make_parents=True)
    if not q or failures or errors:
        out += ["[INFO] ", "[INFO] Results:", "[INFO] "]
        if failures:
            out += ["[ERROR] Failures: "] + failures
        if errors:
            out += ["[ERROR] Errors: "] + errors
        tag = "[ERROR]" if failures or errors else "[INFO]"
        out += [f"{tag} ", f"{tag} Tests run: {tot['run']}, Failures: {tot['fail']}, Errors: {tot['err']}, Skipped: 0", "[INFO] "]
    return not failures and not errors


@soft_command("gradle", help="Gradle (clean, build, test, bootJar, tasks) con tests JUnit ejecutados", area=A_LANG,
              usage="gradle test | gradle build -x test | gradle bootJar | gradle tasks | ./gradlew test")
def gradle(sess, args, stdin):
    ensure_repos(sess)
    pos, o, _ = parse_flags(args, values={"x": ["-x", "--exclude-task"], "p": ["-p", "--project-dir"]},
                            bools={"q": ["-q", "--quiet"], "v": ["-v", "--version"], "i": ["--info"], "offline": ["--offline"], "daemon": ["--no-daemon", "--daemon"],
                                   "scan": ["--scan"], "continue": ["--continue"]}, multi={"tests": ["--tests"]}, allow_unknown=True, cmd="gradle")
    if o["v"]:
        return f"\n------------------------------------------------------------\nGradle 8.11.1\n------------------------------------------------------------\n\nBuild time:    2024-11-20 16:56:46 UTC\nKotlin:        2.0.20\nGroovy:        3.0.22\nJVM:           {JAVAVER} (Eclipse Adoptium {JAVAVER}+11)\nOS:            Linux 6.5.0-41-generic amd64"
    root = sess.path(o["p"]) if o["p"] else project_root(sess, markers=("build.gradle", "build.gradle.kts", "settings.gradle"))
    if not root:
        raise Fail(f"\nFAILURE: Build failed with an exception.\n\n* What went wrong:\nDirectory '{sess.cwd}' does not contain a Gradle build.\n\nBUILD FAILED in 0s", 1)
    tasks = [t for t in pos if not t.startswith("-")] or ["tasks"]
    sp = posixpath.join(root, "settings.gradle")
    name = re.search(r"rootProject\.name\s*=\s*'([^']+)'", sess.vfs.read(sp)).group(1) if sess.vfs.isfile(sp) and re.search(r"rootProject\.name\s*=\s*'([^']+)'", sess.vfs.read(sp)) else posixpath.basename(root)
    bg = sess.vfs.read(posixpath.join(root, "build.gradle")) if sess.vfs.isfile(posixpath.join(root, "build.gradle")) else ""
    vm = re.search(r"version\s*=\s*'([^']+)'", bg)
    ver = vm.group(1) if vm else "unspecified"
    spring = "springframework.boot" in bg
    excluded = {o["x"]} if o["x"] else set()
    out, executed = [], 0
    q = o["q"]
    t0 = random.randint(2, 7)
    main, test = java_project(sess, root)
    build = posixpath.join(root, "build")

    def task(t, outcome=""):
        nonlocal executed
        if not q:
            out.append(f"> Task :{t}{' ' + outcome if outcome else ''}")
        if not outcome:
            executed += 1

    def fail(what, extra=()):
        out.extend(extra)
        out.extend(["", "FAILURE: Build failed with an exception.", "", "* What went wrong:", what, "", "* Try:",
                    "> Run with --stacktrace option to get the stack trace.", "> Run with --info or --debug option to get more log output.", "", f"BUILD FAILED in {t0}s",
                    f"{executed} actionable tasks: {executed} executed"])
        return Result(join(out), "", 1)

    for t in tasks:
        if t == "tasks":
            return join(["", "> Task :tasks", "", "------------------------------------------------------------", f"Tasks runnable from root project '{name}'",
                         "------------------------------------------------------------", "", "Build tasks", "-----------", "assemble - Assembles the outputs of this project.",
                         "bootJar - Assembles an executable jar archive containing the main classes and their dependencies.", "build - Assembles and tests this project.",
                         "clean - Deletes the build directory.", "", "Verification tasks", "------------------", "check - Runs all checks.", "test - Runs the test suite.",
                         "", "Application tasks", "-----------------", "bootRun - Runs this project as a Spring Boot application.", "", f"BUILD SUCCESSFUL in {t0}s", "1 actionable task: 1 executed"])
        if t == "clean":
            task("clean")
            if sess.vfs.exists(build):
                sess.vfs.remove(build, recursive=True)
            continue
        if t not in ("compileJava", "classes", "test", "build", "assemble", "jar", "bootJar", "check", "bootRun"):
            return fail(f"Task '{t}' not found in root project '{name}'.")
        task("compileJava")
        errs = java_compile(sess, main)
        if errs:
            return fail("Execution failed for task ':compileJava'.\n> Compilation failed; see the compiler error output for details.",
                        [f"{p}:{ln}: error: {msg}" for p, ln, msg in errs] + [f"{len(errs)} error"])
        task("processResources", "NO-SOURCE")
        task("classes")
        if t in ("compileJava", "classes"):
            continue
        if t in ("build", "assemble", "jar", "bootJar", "bootRun"):
            task("bootJar" if spring else "jar")
            jar = f"{build}/libs/{name}-{ver}.jar"
            sess.vfs.write(jar, _jar_content(sess, root, name, ver, spring, main), owner=_owner(sess), make_parents=True)
            if spring:
                task("jar")
            task("assemble")
        if t == "bootRun":
            task("bootRun")
            return join(out) + "\n" + java(sess, ["-jar", f"{build}/libs/{name}-{ver}.jar"], "")
        if t in ("test", "build", "check") and "test" not in excluded:
            task("compileTestJava")
            terrs = java_compile(sess, test)
            if terrs:
                return fail("Execution failed for task ':compileTestJava'.\n> Compilation failed; see the compiler error output for details.",
                            [f"{p}:{ln}: error: {msg}" for p, ln, msg in terrs])
            task("processTestResources", "NO-SOURCE")
            task("testClasses")
            only = [x.split(".")[-1].replace("*", "") for x in o["tests"]] or None
            errs, results = java_run_tests(sess, root, only)
            if errs:
                return fail("Execution failed for task ':compileTestJava'.", [f"{p}:{ln}: error: {msg}" for p, ln, msg in errs])
            bad = [(cls, m, s, msg, ln) for cls, rs in results.items() for m, s, msg, ln in rs if s != "passed"]
            total = sum(len(rs) for rs in results.values())
            sess.vfs.write(f"{build}/reports/tests/test/index.html", f"<html><body>{total} tests, {len(bad)} failures</body></html>\n", owner=_owner(sess), make_parents=True)
            if bad:
                task("test", "FAILED")
                lines = [""]
                for cls, m, s, msg, ln in bad:
                    lines += [f"{cls.split('.')[-1]} > {m}() FAILED", f"    {'org.opentest4j.AssertionFailedError' if s == 'failed' else msg.split(':')[0]} at {cls.split('.')[-1]}.java:{ln}", ""]
                lines.append(f"{total} tests completed, {len(bad)} failed")
                return fail(f"Execution failed for task ':test'.\n> There were failing tests. See the report at: file://{build}/reports/tests/test/index.html", lines)
            task("test")
        if t in ("build", "check"):
            task("check")
        if t == "build":
            task("build")
    out += ["", f"BUILD SUCCESSFUL in {t0}s", f"{executed} actionable task{'s' if executed != 1 else ''}: {executed} executed"]
    return join(out) if not q else ""


# ====================================================================== Groovy
@soft_command("groovy", help="Intérprete de Groovy (println, variables y GStrings sencillos)", area=A_LANG,
              usage="groovy -v | groovy -e 'println \"hola\"' | groovy script.groovy")
def groovy(sess, args, stdin):
    if not args:
        raise Fail("error: neither -e or filename provided", 1)
    if args[0] in ("-v", "--version"):
        return f"Groovy Version: 4.0.24 JVM: {JAVAVER} Vendor: Eclipse Adoptium OS: Linux"
    if args[0] == "-e":
        code = args[1] if len(args) > 1 else ""
    else:
        p = sess.path(args[0])
        if not sess.vfs.isfile(p):
            raise Fail(f"Caught: java.io.FileNotFoundException: {p} (No such file or directory)", 1)
        code = sess.vfs.read(p)
    from .lang import balance
    b = balance(code)
    if b:
        return Result("", f"org.codehaus.groovy.control.MultipleCompilationErrorsException: startup failed:\nscript.groovy: {b[0]}: {b[1]}\n1 error", 1)
    vars_, out = {}, []
    for raw in re.split(r"[;\n]", code):
        s = raw.strip()
        if not s or s.startswith("//"):
            continue
        m = re.fullmatch(r"(?:def|String|int|var|final)\s+(\w+)\s*=\s*(.+)", s)
        if m:
            vars_[m.group(1)] = _groovy_val(m.group(2), vars_)
            continue
        m = re.fullmatch(r"println\s*\(?(.*?)\)?", s)
        if m and s.startswith("println"):
            out.append(str(_groovy_val(m.group(1), vars_)) if m.group(1).strip() else "")
    return join(out)


def _groovy_val(expr, vars_):
    e = expr.strip()
    if (e.startswith('"') and e.endswith('"')) or (e.startswith("'") and e.endswith("'")):
        s = e[1:-1]
        if e[0] == '"':
            s = re.sub(r"\$\{(\w+)\}|\$(\w+)", lambda m: str(vars_.get(m.group(1) or m.group(2), m.group(0))), s)
        return s
    v = _simple_eval(e, vars_)
    return v


# ====================================================================== Symfony
def _symfony_root(sess):
    root = project_root(sess, markers=("symfony.lock", "bin/console"))
    if root and sess.vfs.isfile(posixpath.join(root, "composer.json")) and "symfony/" in sess.vfs.read(posixpath.join(root, "composer.json")):
        return root
    return None


def _routes(sess, root):
    out = []
    cdir = posixpath.join(root, "src/Controller")
    if not sess.vfs.isdir(cdir):
        return out
    for p in sorted(sess.vfs.walk(cdir)):
        if not p.endswith(".php"):
            continue
        text = sess.vfs.read(p)
        cls = re.search(r"class\s+(\w+)", text)
        prefix = ""
        pm = re.search(r"#\[Route\('([^']*)'[^\]]*\]\s*(?:final\s+)?class", text)
        if pm:
            prefix = pm.group(1)
        for m in re.finditer(r"#\[Route\('([^']*)'(?:,\s*name:\s*'([^']*)')?(?:,\s*methods:\s*\[([^\]]*)\])?\)\]\s*public function (\w+)", text):
            methods = ",".join(x.strip().strip("'\"") for x in (m.group(3) or "").split(",") if x.strip()) or "ANY"
            out.append((m.group(2) or f"app_{m.group(4).lower()}", methods, prefix + m.group(1), f"App\\Controller\\{cls.group(1) if cls else ''}::{m.group(4)}"))
    return out


def _twig_lint(text):
    opens = re.findall(r"\{%\s*(block|for|if|macro|embed)\b", text)
    closes = re.findall(r"\{%\s*end(block|for|if|macro|embed)\b", text)
    if sorted(opens) != sorted(closes):
        return "Unexpected end of template (falta un {% end... %})"
    if text.count("{{") != text.count("}}"):
        return "Unclosed \"variable\""
    return None


def symfony_console(sess, root, args):
    env_text = sess.vfs.read(posixpath.join(root, ".env")) if sess.vfs.isfile(posixpath.join(root, ".env")) else ""
    env = next((a.split("=", 1)[1] for a in args if a.startswith("--env=")), None) or sess.env.get("APP_ENV") or \
        (re.search(r"^APP_ENV=(\w+)", env_text, re.M).group(1) if re.search(r"^APP_ENV=(\w+)", env_text, re.M) else "dev")
    args = [a for a in args if not a.startswith("--env=") and a not in ("--no-interaction", "-n", "--no-debug")]
    head = f"Symfony 7.2.1 (env: {env}, debug: {'true' if env != 'prod' else 'false'})"
    composer = sess.vfs.read(posixpath.join(root, "composer.json"))
    if not sess.vfs.isdir(posixpath.join(root, "vendor")):
        raise Fail(f"PHP Warning:  require_once({root}/vendor/autoload_runtime.php): Failed to open stream: No such file or directory in {root}/bin/console on line 15\n"
                   "(pista: ejecuta 'composer install' primero)", 255)
    sub = args[0] if args else "list"
    rest = args[1:]
    if sub in ("--version", "-V"):
        return head
    if sub == "list":
        cmds = ["about", "cache:clear", "debug:router", "debug:container", "doctrine:database:create", "doctrine:migrations:diff",
                "doctrine:migrations:migrate", "doctrine:migrations:status", "lint:container", "lint:twig", "lint:yaml"]
        if "maker-bundle" in composer:
            cmds += ["make:controller", "make:entity"]
        return head + "\n\nUsage:\n  command [options] [arguments]\n\nAvailable commands:\n" + join(f"  {c}" for c in cmds)
    if sub == "about":
        return join([" -------------------- ---------------------------------", "  Symfony", " -------------------- ---------------------------------",
                     "  Version              7.2.1", "  Long-Term Support    No", " -------------------- ---------------------------------", "  Kernel",
                     f"  Environment          {env}", f"  Debug                {'true' if env != 'prod' else 'false'}", "  Charset              UTF-8",
                     f"  Cache directory      ./var/cache/{env}", " -------------------- ---------------------------------", "  PHP",
                     "  Version              8.3.6", "  OPcache              Enabled"])
    if sub in ("cache:clear", "c:c", "cache:warmup"):
        sess.vfs.mkdir(posixpath.join(root, f"var/cache/{env}"), parents=True, owner=_owner(sess))
        return f"\n // Clearing the cache for the {env} environment with debug {'true' if env != 'prod' else 'false'}\n\n [OK] Cache for the \"{env}\" environment (debug={'true' if env != 'prod' else 'false'}) was successfully cleared.\n"
    if sub == "debug:router":
        rows = _routes(sess, root)
        w = max([14] + [len(r[0]) for r in rows])
        return join([f" {'-' * w} -------- -------- ------ {'-' * 24}", f"  {'Name':<{w - 1}} Method   Scheme   Host   Path", f" {'-' * w} -------- -------- ------ {'-' * 24}"] +
                    [f"  {n:<{w - 1}} {m:<8} ANY      ANY    {p}" for n, m, p, _ in rows] + [f" {'-' * w} -------- -------- ------ {'-' * 24}"])
    if sub == "lint:twig":
        tdir = posixpath.join(root, rest[0] if rest else "templates")
        errs = []
        files = [p for p in sess.vfs.walk(tdir) if p.endswith(".twig")]
        for p in files:
            e = _twig_lint(sess.vfs.read(p))
            if e:
                errs.append(f"ERROR  in {posixpath.relpath(p, root)} (line 1)\n  >> {e}")
        if errs:
            return Result(join(errs) + f"\n\n [WARNING] {len(files) - len(errs)} Twig files have valid syntax and {len(errs)} contain errors.", "", 1)
        return f"\n [OK] All {len(files)} Twig files contain valid syntax.\n"
    if sub == "lint:yaml":
        files = [p for p in sess.vfs.walk(posixpath.join(root, rest[0] if rest else "config")) if p.endswith((".yaml", ".yml"))]
        for p in files:
            for i, l in enumerate(sess.vfs.read(p).splitlines(), 1):
                if "\t" in l:
                    return Result(f"[ERROR] in {posixpath.relpath(p, root)}\n>> A YAML file cannot contain tabs as indentation at line {i}", "", 1)
        return f"\n [OK] All {len(files)} YAML files contain valid syntax.\n"
    if sub == "lint:container":
        return "\n [OK] The container was linted successfully: all services are injected with values that are compatible with their type declarations.\n"
    if sub == "debug:container":
        return "Symfony Container Services\n==========================\n\n ----------------------------------- -----------------------------------\n  Service ID                          Class name\n ----------------------------------- -----------------------------------\n" + \
               join(f"  {r[3].split('::')[0]:<35} {r[3].split('::')[0]}" for r in {r[3].split('::')[0]: r for r in _routes(sess, root)}.values())
    if sub.startswith("make:"):
        if "maker-bundle" not in composer:
            raise Fail(f'\n  There are no commands defined in the "make" namespace.\n\n  You may be looking for a command provided by the "MakerBundle" which is currently not installed. Try running "composer require symfony/maker-bundle --dev".\n', 1)
        if not rest:
            raise Fail(f'\n  Not enough arguments (missing: "{"controller-class" if sub == "make:controller" else "name"}").\n', 1)
        name = rest[0]
        if sub == "make:controller":
            cname = name if name.endswith("Controller") else name + "Controller"
            base = cname[:-10]
            snake = re.sub(r"(?<!^)(?=[A-Z])", "_", base).lower()
            cp = posixpath.join(root, f"src/Controller/{cname}.php")
            if sess.vfs.exists(cp):
                raise Fail(f"\n [ERROR] The file \"src/Controller/{cname}.php\" can't be generated because it already exists.\n", 1)
            _w(sess, cp, f"<?php\n\nnamespace App\\Controller;\n\nuse Symfony\\Bundle\\FrameworkBundle\\Controller\\AbstractController;\nuse Symfony\\Component\\HttpFoundation\\Response;\n"
                         f"use Symfony\\Component\\Routing\\Attribute\\Route;\n\nfinal class {cname} extends AbstractController\n{{\n    #[Route('/{snake}', name: 'app_{snake}')]\n"
                         f"    public function index(): Response\n    {{\n        return $this->render('{snake}/index.html.twig', [\n            'controller_name' => '{cname}',\n        ]);\n    }}\n}}\n")
            _w(sess, posixpath.join(root, f"templates/{snake}/index.html.twig"), "{% extends 'base.html.twig' %}\n\n{% block title %}Hello {{ controller_name }}!{% endblock %}\n\n{% block body %}\n<h1>Hello {{ controller_name }}! ✅</h1>\n{% endblock %}\n")
            return f" created: src/Controller/{cname}.php\n created: templates/{snake}/index.html.twig\n\n           \n  Success! \n           \n\n Next: Open your new controller class and add some pages!"
        if sub == "make:entity":
            ep = posixpath.join(root, f"src/Entity/{name}.php")
            _w(sess, ep, f"<?php\n\nnamespace App\\Entity;\n\nuse App\\Repository\\{name}Repository;\nuse Doctrine\\ORM\\Mapping as ORM;\n\n#[ORM\\Entity(repositoryClass: {name}Repository::class)]\n"
                         f"class {name}\n{{\n    #[ORM\\Id]\n    #[ORM\\GeneratedValue]\n    #[ORM\\Column]\n    private ?int $id = null;\n\n    public function getId(): ?int\n    {{\n        return $this->id;\n    }}\n}}\n")
            _w(sess, posixpath.join(root, f"src/Repository/{name}Repository.php"), f"<?php\n\nnamespace App\\Repository;\n\nuse App\\Entity\\{name};\nuse Doctrine\\Bundle\\DoctrineBundle\\Repository\\ServiceEntityRepository;\n\n"
                                                                                  f"class {name}Repository extends ServiceEntityRepository\n{{\n}}\n")
            return f" created: src/Entity/{name}.php\n created: src/Repository/{name}Repository.php\n\n  Success! \n\n Next: When you're ready, create a migration with php bin/console make:migration"
        raise Fail(f'Command "{sub}" is not defined.', 1)
    st = sess.state.setdefault("symfony", {}).setdefault(root, {"db": False, "migrated": []})
    if sub == "doctrine:database:create":
        if st["db"] and "--if-not-exists" not in rest:
            raise Fail("Could not create database `shop` for connection named default\nAn exception occurred while executing a query: SQLSTATE[HY000]: General error: 1007 Can't create database 'shop'; database exists", 1)
        st["db"] = True
        sess.save()
        return "Created database `shop` for connection named default"
    mdir = posixpath.join(root, "migrations")
    migs = sorted(f[:-4] for f in (sess.vfs.listdir(mdir) if sess.vfs.isdir(mdir) else []) if f.startswith("Version") and f.endswith(".php"))
    if sub in ("doctrine:migrations:diff", "make:migration"):
        ents = [posixpath.basename(p)[:-4] for p in sess.vfs.walk(posixpath.join(root, "src/Entity")) if p.endswith(".php")] if sess.vfs.isdir(posixpath.join(root, "src/Entity")) else []
        covered = "".join(sess.vfs.read(posixpath.join(mdir, m + ".php")) for m in migs)
        new = [e for e in ents if f"CREATE TABLE {e.lower()}" not in covered]
        if not new:
            return "\n [ERROR] No database changes were detected.\n"
        v = "Version" + now().strftime("%Y%m%d%H%M%S")
        _w(sess, posixpath.join(mdir, v + ".php"), "<?php\n\ndeclare(strict_types=1);\n\nnamespace DoctrineMigrations;\n\nuse Doctrine\\DBAL\\Schema\\Schema;\nuse Doctrine\\Migrations\\AbstractMigration;\n\n"
                                                   f"final class {v} extends AbstractMigration\n{{\n    public function up(Schema $schema): void\n    {{\n" +
                                                   "".join(f"        $this->addSql('CREATE TABLE {e.lower()} (id INT AUTO_INCREMENT NOT NULL, PRIMARY KEY(id))');\n" for e in new) + "    }\n}\n")
        return f"\n Generated new migration class to \"{mdir}/{v}.php\"\n\n To run just this migration for testing purposes, you can use migrations:execute --up 'DoctrineMigrations\\\\{v}'\n\n To revert the migration you can use migrations:execute --down 'DoctrineMigrations\\\\{v}'"
    if sub == "doctrine:migrations:status":
        return join([f"+----------------------+----------------------+", f"| Current Version      | {(st['migrated'][-1] if st['migrated'] else '0'):<20} |",
                     f"| Executed             | {len(st['migrated']):<20} |", f"| Available            | {len(migs):<20} |",
                     f"| New                  | {len([m for m in migs if m not in st['migrated']]):<20} |", "+----------------------+----------------------+"])
    if sub == "doctrine:migrations:migrate":
        if not st["db"]:
            raise Fail("In ExceptionConverter.php line 101:\n\n  An exception occurred in the driver: SQLSTATE[HY000] [1049] Unknown database 'shop'\n\n(pista: php bin/console doctrine:database:create)", 1)
        pend = [m for m in migs if m not in st["migrated"]]
        if not pend:
            return "\n [OK] Already at the latest version (\"DoctrineMigrations\\" + (st["migrated"][-1] if st["migrated"] else "0") + "\")\n"
        if sess.interactive and "--no-interaction" not in args:
            pass
        st["migrated"] += pend
        sess.save()
        return " WARNING! You are about to execute a migration in database \"shop\" that could result in schema changes and data loss. Are you sure you wish to continue? (yes/no) [yes]:\n > \n\n" + \
               join(f"[notice] Migrating up to DoctrineMigrations\\{m}" for m in pend) + f"\n[notice] finished in {random.randint(40, 200)}.3ms, used 20M memory, {len(pend)} migrations executed, {len(pend)} sql queries\n\n [OK] Successfully migrated to version: DoctrineMigrations\\{pend[-1]}\n"
    raise Fail(f'\n  Command "{sub}" is not defined.\n', 1)


def _wrap_php():
    """Añade `php bin/console ...` al comando php de lang.py sin cambiar el resto de su comportamiento."""
    orig = COMMANDS.get("php")
    if not orig or getattr(orig, "_devtools_wrapped", False):
        return

    def php_wrapper(sess, args, stdin):
        if args and (args[0] == "bin/console" or args[0].endswith("/bin/console")):
            p = sess.path(args[0])
            if not sess.vfs.isfile(p):
                raise Fail(f"Could not open input file: {args[0]}", 1)
            return symfony_console(sess, posixpath.dirname(posixpath.dirname(p)), args[1:])
        return orig(sess, args, stdin)
    php_wrapper._names = getattr(orig, "_names", ("php",))
    php_wrapper._devtools_wrapped = True
    for n in php_wrapper._names:
        if COMMANDS.get(n) is orig:
            COMMANDS[n] = php_wrapper


_wrap_php()


@soft_command("symfony", help="Symfony CLI (new, server:start, check:requirements, check:security, console)", area=A_DEV,
              usage="symfony new shop --webapp | symfony server:start -d | symfony check:security | symfony console debug:router")
def symfony(sess, args, stdin):
    ensure_repos(sess)
    if not args or args[0] in ("help", "--help"):
        return "Symfony CLI version 5.10.6 (c) 2021-2026 Fabien Potencier\n\nUsage:\n  symfony [command]\n\nCommands:\n  new                 Create a new Symfony project\n  server:start        Run a local web server\n  server:stop         Stop the local web server\n  check:requirements  Check requirements for running Symfony\n  check:security      Check security vulnerabilities in composer.lock\n  console             Runs the Symfony Console (bin/console)\n  composer            Runs Composer"
    sub, rest = args[0], args[1:]
    if sub in ("version", "-V", "--version"):
        return "Symfony CLI version 5.10.6 (c) 2021-2026 Fabien Potencier (2024-12-03T09:52:07Z - stable)"
    if sub == "new":
        pos, o, _ = parse_flags(rest, values={"version": ["--version"], "php": ["--php"], "dir": ["--dir"]}, bools={"webapp": ["--webapp"], "no-git": ["--no-git"], "docker": ["--docker"]}, cmd="symfony")
        if not pos:
            raise Fail("A directory must be passed as an argument or via the --dir option", 1)
        root = sess.path(pos[0])
        if sess.vfs.exists(root):
            raise Fail(f'  Project directory "{pos[0]}" already exists.', 1)
        files = dict(SYMFONY_SHOP)
        files.pop("src/Controller/ProductController.php")
        for k in [k for k in files if k.startswith("templates/product")]:
            files.pop(k)
        cj = json.loads(files["composer.json"])
        cj["name"] = f"tienda/{posixpath.basename(root)}"
        if not o["webapp"]:
            cj["require"] = {k: v for k, v in cj["require"].items() if "doctrine" not in k and "twig" not in k}
            cj["require-dev"] = {}
            files = {k: v for k, v in files.items() if not k.startswith(("templates/", "migrations/"))}
        files["composer.json"] = json.dumps(cj, indent=4) + "\n"
        files["symfony.lock"] = "{}\n"
        files.update(_wrapper_scripts(root, "symfony"))
        _write_tree(sess, root, files, ("bin/console",))
        sess.vfs.mkdir(posixpath.join(root, "vendor"), parents=True, owner=_owner(sess))
        sess.vfs.write(posixpath.join(root, "composer.lock"), json.dumps({"content-hash": sha(files["composer.json"], 32), "packages": []}) + "\n", owner=_owner(sess))
        if not o["no-git"] and sess.host["type"] == "workstation":
            try:
                gitsim.init_seed_repo(sess.store, sess.vfs, root, ["Add initial set of files"], sess.username, None)
            except Exception:
                pass
        ver = o["version"] or "7.2"
        return join([f"* Creating a new Symfony {ver} project with Composer", f"  (running /usr/local/bin/composer create-project symfony/skeleton {root} {ver}.* --no-interaction)", ""] +
                    (["* Setting up the project under Git version control", f"  (running git init {root})", ""] if not o["no-git"] else []) +
                    (["  (running composer require webapp --no-interaction)", ""] if o["webapp"] else []) +
                    ["", f" [OK] Your project is now ready in {root}"])
    if sub in ("server:start", "serve", "local:server:start"):
        root = _symfony_root(sess)
        if not root:
            raise Fail("  The current directory is not a Symfony project (no bin/console found).", 1)
        port = next((a.split("=", 1)[1] for a in rest if a.startswith("--port=")), "8000")
        sess.state.setdefault("symfony_servers", {})[root] = port
        sess.save()
        return join([f"                                                                          ", f" [OK] Web server listening                                                ",
                     f"      The Web server is using PHP CLI 8.3.6                               ", f"      http://127.0.0.1:{port}                                            ",
                     "" if "-d" in rest else "(simulador: usa -d para dejarlo en segundo plano; el servidor no queda en primer plano)"])
    if sub in ("server:stop", "local:server:stop"):
        root = _symfony_root(sess)
        if root and sess.state.get("symfony_servers", {}).pop(root, None):
            sess.save()
            return "Stopping Web Server... [OK]"
        return " [OK] The Web server is not running"
    if sub in ("server:status", "server:list"):
        srv = sess.state.get("symfony_servers", {})
        if not srv:
            return "Not Running"
        return join(f"Local Web Server\n    Listening on http://127.0.0.1:{p}\n    Directory: {d}" for d, p in srv.items())
    if sub in ("check:requirements", "local:check:requirements"):
        return "\nSymfony Requirements Checker\n~~~~~~~~~~~~~~~~~~~~~~~~~~~~\n\n> PHP is using the following php.ini file:\n  /etc/php/8.3/cli/php.ini\n\n> Checking Symfony requirements:\n\n...........................\n\n [OK]                                         \n Your system is ready to run Symfony projects \n"
    if sub in ("check:security", "security:check", "local:check:security"):
        root = _symfony_root(sess) or sess.cwd
        if not sess.vfs.isfile(posixpath.join(root, "composer.lock")):
            raise Fail(f"Unable to find a composer.lock file in {root}", 1)
        return "Symfony Security Check Report\n=============================\n\nNo packages have known vulnerabilities."
    if sub == "console":
        root = _symfony_root(sess)
        if not root:
            raise Fail("  The current directory is not a Symfony project (no bin/console found).", 1)
        return symfony_console(sess, root, rest)
    if sub == "composer":
        return COMMANDS["composer"](sess, rest, stdin)
    if sub in ("php",):
        return COMMANDS["php"](sess, rest, stdin)
    if sub in ("local:php:list",):
        return "┌─────────┬────────────────┬─────────┬──────────┐\n│ Version │   Directory    │ PHP CLI │  Default │\n├─────────┼────────────────┼─────────┼──────────┤\n│ 8.3.6   │ /usr           │ php8.3  │    ⭐    │\n└─────────┴────────────────┴─────────┴──────────┘"
    raise Fail(f'Command "{sub}" does not exist', 1)


# ====================================================================== NestJS / TypeScript
def _nest_root(sess):
    return project_root(sess, markers=("nest-cli.json",))


def ts_errors(sess, root):
    from .lang import balance
    errs = []
    src = posixpath.join(root, "src")
    files = [p for p in sess.vfs.walk(src) if p.endswith(".ts")] if sess.vfs.isdir(src) else []
    for p in files:
        t = sess.vfs.read(p)
        rel = posixpath.relpath(p, root)
        b = balance(t)
        if b:
            errs.append((rel, b[0], 1, "TS1005", "'}' expected."))
            continue
        for m in re.finditer(r"from\s+['\"](\.[^'\"]+)['\"]", t):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(p), m.group(1)))
            if not any(sess.vfs.isfile(target + ext) for ext in (".ts", "/index.ts", ".js")):
                ln = t[:m.start()].count("\n") + 1
                errs.append((rel, ln, m.start(1) - t.rfind("\n", 0, m.start()) , "TS2307", f"Cannot find module '{m.group(1)}' or its corresponding type declarations."))
        for i, line in enumerate(t.splitlines(), 1):
            m = re.search(r"(?:const|let|var)\s+(\w+)\s*:\s*(number|string|boolean)\s*=\s*(.+?);", line)
            if m:
                val = m.group(3).strip()
                actual = "string" if re.fullmatch(r"(['\"`]).*\1", val) else "number" if re.fullmatch(r"-?\d+(\.\d+)?", val) else "boolean" if val in ("true", "false") else None
                if actual and actual != m.group(2):
                    errs.append((rel, i, m.start(1) + 1, "TS2322", f"Type '{actual}' is not assignable to type '{m.group(2)}'."))
            m = re.search(r"\)\s*:\s*(number|string)\s*\{", line)
            if m:
                body_ret = re.search(r"return\s+(['\"`]).*?\1\s*;", "\n".join(t.splitlines()[i:i + 4]))
                if m.group(1) == "number" and body_ret:
                    errs.append((rel, i + 1, 5, "TS2322", "Type 'string' is not assignable to type 'number'."))
    return errs, files


def _ts_report(errs):
    lines = [f"{f}({l},{c}): error {code}: {msg}" for f, l, c, code, msg in errs]
    files = sorted({e[0] for e in errs})
    if len(errs) == 1:
        lines += ["", f"Found 1 error in {errs[0][0]}:{errs[0][1]}"]
    else:
        lines += ["", f"Found {len(errs)} errors in {len(files)} file{'s' if len(files) > 1 else ''}."]
    return join(lines)


@soft_command("tsc", help="Compilador de TypeScript (comprobación de tipos e imports)", area=A_DEV, usage="tsc --noEmit | tsc -p tsconfig.json | tsc -v")
def tsc(sess, args, stdin):
    ensure_repos(sess)
    if args and args[0] in ("-v", "--version"):
        return "Version 5.7.2"
    root = project_root(sess, markers=("tsconfig.json",))
    if not root:
        raise Fail("error TS5057: Cannot find a tsconfig.json file at the specified directory: './'.", 1)
    errs, files = ts_errors(sess, root)
    if errs:
        return Result(_ts_report(errs), "", 2)
    if "--noEmit" not in args:
        try:
            out_dir = json.loads(sess.vfs.read(posixpath.join(root, "tsconfig.json"))).get("compilerOptions", {}).get("outDir", "./dist")
        except ValueError:
            out_dir = "./dist"
        for p in files:
            rel = posixpath.relpath(p, posixpath.join(root, "src"))
            _w(sess, posixpath.normpath(posixpath.join(root, out_dir, rel[:-3] + ".js")), f"\"use strict\";\n// (simulador) compilado desde src/{rel}\n")
    return ""


def _nest_modules(sess, root):
    """{fichero_módulo: {name, controllers, providers, imports}}"""
    mods = {}
    for p in sess.vfs.walk(posixpath.join(root, "src")):
        if not p.endswith(".module.ts"):
            continue
        t = sess.vfs.read(p)
        name = re.search(r"export class (\w+)", t)

        def lst(key):
            m = re.search(rf"{key}\s*:\s*\[([^\]]*)\]", t)
            return [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []
        mods[p] = {"name": name.group(1) if name else "", "controllers": lst("controllers"), "providers": lst("providers"), "imports": lst("imports")}
    return mods


def nest_boot(sess, root):
    """Devuelve (líneas de log, error)."""
    mods = _nest_modules(sess, root)
    by_name = {m["name"]: m for m in mods.values()}
    app = by_name.get("AppModule")
    if not app:
        return [], "Error: Nest can't find AppModule (src/app.module.ts)"
    loaded, queue = [], ["AppModule"]
    while queue:
        n = queue.pop(0)
        if n in loaded or n not in by_name:
            continue
        loaded.append(n)
        queue += [i.split("(")[0].split(".")[0] for i in by_name[n]["imports"]]
    pid = random.randint(10000, 60000)
    ts = now().strftime("%m/%d/%Y, %I:%M:%S %p")
    pre = f"[Nest] {pid}  - {ts}     LOG"
    out = [f"{pre} [NestFactory] Starting Nest application..."]
    ctrl_files = {}
    for p in sess.vfs.walk(posixpath.join(root, "src")):
        if p.endswith(".controller.ts"):
            t = sess.vfs.read(p)
            cm = re.search(r"export class (\w+)", t)
            if cm:
                ctrl_files[cm.group(1)] = t
    for n in loaded:
        m = by_name[n]
        for c in m["controllers"]:
            t = ctrl_files.get(c, "")
            ctor = re.search(r"constructor\(([^)]*)\)", t)
            if ctor:
                for i, dep in enumerate(re.findall(r":\s*(\w+)", ctor.group(1))):
                    if dep not in m["providers"]:
                        args = ", ".join("?" if j == i else d for j, d in enumerate(re.findall(r":\s*(\w+)", ctor.group(1))))
                        err = (f"[Nest] {pid}  - {ts}   ERROR [ExceptionHandler] UnknownDependenciesException [Error]: Nest can't resolve dependencies of the {c} ({args}). "
                               f"Please make sure that the argument {dep} at index [{i}] is available in the {n} context.\n\nPotential solutions:\n- Is {n} a valid NestJS module?\n"
                               f"- If {dep} is a provider, is it part of the current {n}?\n- If {dep} is exported from a separate @Module, is that module imported within {n}?")
                        return out, err
        out.append(f"{pre} [InstanceLoader] {n} dependencies initialized +{random.randint(1, 20)}ms")
    for n in loaded:
        for c in by_name[n]["controllers"]:
            t = ctrl_files.get(c, "")
            base = re.search(r"@Controller\(\s*['\"]?([^'\")]*)['\"]?\s*\)", t)
            prefix = "/" + base.group(1).strip("/") if base and base.group(1) else ""
            out.append(f"{pre} [RoutesResolver] {c} {{{prefix or '/'}}}: +{random.randint(1, 5)}ms")
            for m in re.finditer(r"@(Get|Post|Put|Patch|Delete)\(\s*['\"]?([^'\")]*)['\"]?\s*\)", t):
                path = (prefix + ("/" + m.group(2).strip("/") if m.group(2) else "")) or "/"
                out.append(f"{pre} [RouterExplorer] Mapped {{{path}, {m.group(1).upper()}}} route +{random.randint(0, 3)}ms")
    out.append(f"{pre} [NestApplication] Nest application successfully started +{random.randint(1, 4)}ms")
    return out, None


SCHEMATICS = {"module": "module", "mo": "module", "controller": "controller", "co": "controller", "service": "service", "s": "service",
              "resource": "resource", "res": "resource"}


def _pascal(n):
    return "".join(x.capitalize() for x in re.split(r"[-_]", n))


@soft_command("nest", help="Nest CLI (new, generate, build, start, info)", area=A_DEV,
              usage="nest new api | nest g resource orders | nest build | nest start | nest start --watch | nest info")
def nest(sess, args, stdin):
    ensure_repos(sess)
    if not args or args[0] in ("--help", "-h"):
        return "Usage: nest <command> [options]\n\nCommands:\n  new|n [options] [name]           Generate Nest application.\n  build [options] [app]            Build Nest application.\n  start [options] [app]            Run Nest application.\n  info|i                           Display Nest project details.\n  generate|g [options] <schematic> [name]"
    if args[0] in ("-v", "--version"):
        return "10.4.9"
    sub, rest = args[0], args[1:]
    if sub in ("new", "n"):
        pos = [a for a in rest if not a.startswith("-")]
        if not pos:
            raise Fail("Error: Missing required argument 'name'", 1)
        root = sess.path(pos[0])
        if sess.vfs.exists(root):
            raise Fail(f"Error: A merge conflicted on path \"/{pos[0]}/package.json\".", 1)
        files = _nest_files(posixpath.basename(root))
        _write_tree(sess, root, files)
        out = ["⚡  We will scaffold your app in a few seconds..", ""] + [f"CREATE {posixpath.basename(root)}/{k} ({len(v)} bytes)" for k, v in files.items()]
        if "--skip-install" not in rest:
            from .lang import _deps_hash
            pkg = json.loads(files["package.json"])
            sess.vfs.write(posixpath.join(root, "package-lock.json"), json.dumps({"name": pkg["name"], "version": pkg["version"], "lockfileVersion": 3,
                                                                                    "deps_hash": _deps_hash(pkg), "packages": {}}) + "\n", owner=_owner(sess))
            sess.vfs.mkdir(posixpath.join(root, "node_modules/.bin"), parents=True, owner=_owner(sess))
            out += ["", "✔ Installation in progress... ☕", "", "🚀  Successfully created project " + posixpath.basename(root),
                    "👉  Get started with the following commands:", "", f"$ cd {posixpath.basename(root)}", "$ npm run start"]
        return join(out)
    root = _nest_root(sess)
    if sub in ("info", "i"):
        return join(["", "[System Information]", "OS Version     : Linux 6.5", "NodeJS Version : v20.14.0", "NPM Version    : 10.7.0", "",
                     "[Nest CLI]", "Nest CLI Version : 10.4.9", "", "[Nest Platform Information]", "platform-express version : 10.4.15",
                     "common version           : 10.4.15", "core version             : 10.4.15"])
    if not root:
        raise Fail("Error: Could not find \"nest-cli.json\" (¿estás dentro de un proyecto Nest? p. ej. cd ~/repos/nest-api)", 1)
    if sub in ("generate", "g"):
        pos = [a for a in rest if not a.startswith("-")]
        if len(pos) < 2:
            raise Fail("Error: Missing required arguments: schematic, name", 1)
        sch = SCHEMATICS.get(pos[0])
        if not sch:
            raise Fail(f"Error: Invalid schematic \"{pos[0]}\". Please, ensure that \"{pos[0]}\" exists in this collection.", 1)
        name = pos[1].lower()
        P = _pascal(name)
        d = posixpath.join(root, "src", name)
        out = []
        created = {}
        if sch in ("service", "resource"):
            created[f"{name}.service.ts"] = f"import {{ Injectable }} from '@nestjs/common';\n\n@Injectable()\nexport class {P}Service {{\n  findAll() {{\n    return `This action returns all {name}`;\n  }}\n}}\n"
        if sch in ("controller", "resource"):
            inj = f"\n  constructor(private readonly {name}Service: {P}Service) {{}}\n" if sch == "resource" else ""
            imp = f"import {{ {P}Service }} from './{name}.service';\n" if sch == "resource" else ""
            body = f"  @Get()\n  findAll() {{\n    return this.{name}Service.findAll();\n  }}\n\n  @Get(':id')\n  findOne(@Param('id') id: string) {{\n    return `#${{id}}`;\n  }}\n\n  @Post()\n  create() {{\n    return 'created';\n  }}\n" if sch == "resource" else ""
            created[f"{name}.controller.ts"] = f"import {{ Controller, Get, Param, Post }} from '@nestjs/common';\n{imp}\n@Controller('{name}')\nexport class {P}Controller {{{inj}\n{body}}}\n"
        if sch in ("module", "resource"):
            ctrl = f"\n  controllers: [{P}Controller]," if sch == "resource" else ""
            prov = f"\n  providers: [{P}Service]," if sch == "resource" else ""
            imps = (f"import {{ {P}Controller }} from './{name}.controller';\nimport {{ {P}Service }} from './{name}.service';\n" if sch == "resource" else "")
            created[f"{name}.module.ts"] = f"import {{ Module }} from '@nestjs/common';\n{imps}\n@Module({{{ctrl}{prov}\n}})\nexport class {P}Module {{}}\n"
        for f, c in created.items():
            _w(sess, posixpath.join(d, f), c)
            out.append(f"CREATE src/{name}/{f} ({len(c)} bytes)")
        # registrar en el módulo padre (como hace Nest)
        target_mod = posixpath.join(d, f"{name}.module.ts") if sch in ("controller", "service") and sess.vfs.isfile(posixpath.join(d, f"{name}.module.ts")) else posixpath.join(root, "src/app.module.ts")
        mt = sess.vfs.read(target_mod)
        rel_imp = "./" + posixpath.relpath(posixpath.join(d, f"{name}.{sch if sch != 'resource' else 'module'}"), posixpath.dirname(target_mod))
        cls = f"{P}{'Module' if sch in ('module', 'resource') else sch.capitalize()}"
        key = {"module": "imports", "resource": "imports", "controller": "controllers", "service": "providers"}[sch]
        if cls not in mt:
            mt = f"import {{ {cls} }} from '{rel_imp}';\n" + mt
            if re.search(rf"{key}\s*:\s*\[", mt):
                mt = re.sub(rf"({key}\s*:\s*\[)\s*([^\]]*)\]", lambda m: f"{m.group(1)}{(m.group(2).strip().rstrip(',') + ', ') if m.group(2).strip() else ''}{cls}]", mt, count=1)
            else:
                mt = re.sub(r"@Module\(\{", f"@Module({{\n  {key}: [{cls}],", mt, count=1)
            _w(sess, target_mod, mt)
            out.append(f"UPDATE {posixpath.relpath(target_mod, root)} ({len(mt)} bytes)")
        return join(out)
    if sub == "build":
        errs, files = ts_errors(sess, root)
        if errs:
            return Result(_ts_report(errs), "", 1)
        for p in files:
            rel = posixpath.relpath(p, posixpath.join(root, "src"))
            _w(sess, posixpath.join(root, "dist", rel[:-3] + ".js"), f"\"use strict\";\n// (simulador) compilado desde src/{rel}\n")
        return ""
    if sub == "start":
        if not sess.vfs.isdir(posixpath.join(root, "node_modules")):
            raise Fail("Error: Cannot find module '@nestjs/core'\n(pista: npm install)", 1)
        errs, _ = ts_errors(sess, root)
        if errs:
            return Result(_ts_report(errs), "", 1)
        logs, err = nest_boot(sess, root)
        head = []
        if "--watch" in rest or "-w" in rest:
            head = [f"[{now().strftime('%I:%M:%S %p')}] Starting compilation in watch mode...", "", f"[{now().strftime('%I:%M:%S %p')}] Found 0 errors. Watching for file changes.", ""]
        if err:
            return Result(join(head + logs), err, 1)
        return join(head + logs + ["(simulador: la aplicación no queda en primer plano)"])
    raise Fail(f"error: unknown command '{sub}'", 1)


# ====================================================================== Claude Code (simulado)
CLAUDE_VERSION = "2.0.14"


def _detect_stack(sess, root):
    v = sess.vfs
    st = []
    if v.isfile(posixpath.join(root, "pyproject.toml")) or v.isfile(posixpath.join(root, "requirements.txt")):
        fw = "FastAPI" if any("fastapi" in v.read(p) for p in [posixpath.join(root, f) for f in ("requirements.txt", "pyproject.toml")] if v.isfile(p)) else "Python"
        st.append(("Python/" + fw, ["python3 -m venv .venv && source .venv/bin/activate", "pip install -r requirements-dev.txt" if v.isfile(posixpath.join(root, "requirements-dev.txt")) else "pip install -r requirements.txt",
                                    "pytest -q --cov=app", "uvicorn app.main:app --reload"]))
    if v.isfile(posixpath.join(root, "pom.xml")):
        st.append(("Java 17 / Maven (Spring Boot)", ["mvn -q test", "mvn package", "java -jar target/*.jar"]))
    elif v.isfile(posixpath.join(root, "build.gradle")):
        st.append(("Java / Gradle", ["./gradlew test", "./gradlew build"]))
    if v.isfile(posixpath.join(root, "composer.json")):
        cj = v.read(posixpath.join(root, "composer.json"))
        if "symfony/" in cj:
            st.append(("PHP/Symfony 7", ["composer install", "php bin/console debug:router", "php bin/console lint:twig", "vendor/bin/phpunit"]))
        else:
            st.append(("PHP", ["composer install", "vendor/bin/phpunit", "vendor/bin/phpstan analyse src"]))
    if v.isfile(posixpath.join(root, "nest-cli.json")):
        st.append(("Node.js/NestJS (TypeScript)", ["npm ci", "npm run build", "npm run start:dev", "npx tsc --noEmit"]))
    elif v.isfile(posixpath.join(root, "package.json")):
        st.append(("Node.js", ["npm ci", "npm run build", "npm test"]))
    if v.isfile(posixpath.join(root, "go.mod")):
        st.append(("Go", ["go build ./...", "go test ./... -race", "go vet ./..."]))
    if v.isfile(posixpath.join(root, "kustomization.yaml")) or v.isdir(posixpath.join(root, "overlays")):
        st.append(("Kubernetes/Kustomize", ["kustomize build overlays/<entorno>", "kubectl apply -k overlays/<entorno> --dry-run=server"]))
    return st


def _claude_root(sess):
    return gitsim.find_root(sess) or project_root(sess) or sess.cwd


def _run_tests_summary(sess, root):
    v = sess.vfs
    if v.isfile(posixpath.join(root, "pom.xml")):
        errs, results = java_run_tests(sess, root)
        if errs:
            return "No compila: " + "; ".join(f"{posixpath.relpath(p, root)}:{l} {m.splitlines()[0]}" for p, l, m in errs)
        bad = [(c.split('.')[-1], m, msg, ln) for c, rs in results.items() for m, s, msg, ln in rs if s != "passed"]
        total = sum(len(rs) for rs in results.values())
        if not bad:
            return f"He ejecutado `mvn test`: {total} tests JUnit en verde."
        return f"He ejecutado `mvn test`: {len(bad)} de {total} tests fallan:\n" + join(f"  - {c}.{m} (línea {ln}): {msg}" for c, m, msg, ln in bad)
    if any(v.isfile(posixpath.join(root, m)) for m in ("pyproject.toml", "pytest.ini", "requirements.txt")):
        if "pytest" not in env_pkgs(sess):
            return "Quería ejecutar `pytest`, pero no está instalado en el entorno activo. Ejecuta primero:\n  python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements-dev.txt"
        res, _ = run_pytest_engine(sess, root)
        if "fatal" in res:
            return "pytest no pudo ejecutarse: " + res["fatal"]
        rs = res["results"]
        bad = [r for r in rs if r["outcome"] in ("failed", "error")]
        if not bad:
            return f"He ejecutado `pytest`: {len(rs)} tests pasan."
        return f"He ejecutado `pytest`: {len(bad)} de {len(rs)} fallan:\n" + join(
            f"  - {r['nodeid']}: {((r.get('msg') or r.get('repr') or '').splitlines() or [''])[-1 if r.get('collect') else 0]}" for r in bad) + \
            "\nSugerencia: revisa el cambio más reciente en el código bajo prueba (git diff) antes de tocar los tests."
    return "No he encontrado una suite de tests reconocible en este directorio."


def _claude_md(sess, root):
    stack = _detect_stack(sess, root)
    top = [n for n in sess.vfs.listdir(root) if not n.startswith(".")]
    lines = ["# CLAUDE.md", "", "This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.", "",
             "## Project overview", "", f"Repository `{posixpath.basename(root)}`. Stack: {', '.join(s for s, _ in stack) or 'sin detectar'}.", "", "## Commands", ""]
    for s, cmds in stack:
        lines += [f"### {s}", "", "```bash"] + cmds + ["```", ""]
    lines += ["## Layout", ""] + [f"- `{n}{'/' if sess.vfs.isdir(posixpath.join(root, n)) else ''}`" for n in sorted(top)] + ["",
              "## Conventions", "", "- Keep changes small and covered by tests; run the test command before committing.",
              "- Never commit secrets (.env, credentials); use the platform secret store.", "- Follow Git Flow: feature branches + pull requests to main.", ""]
    return "\n".join(lines)


def claude_answer(sess, prompt, stdin=""):
    root = _claude_root(sess)
    p = prompt.strip()
    low = p.lower()
    rel = posixpath.relpath(root, sess.home) if root.startswith(sess.home) else root
    if low.startswith("/init") or "claude.md" in low:
        content = _claude_md(sess, root)
        existed = sess.vfs.isfile(posixpath.join(root, "CLAUDE.md"))
        _w(sess, posixpath.join(root, "CLAUDE.md"), content)
        return f"{'Updated' if existed else 'Created'} CLAUDE.md in ~/{rel} with the project overview, build/test commands and conventions ({len(content.splitlines())} lines)."
    if stdin.strip():
        lines = stdin.strip().splitlines()
        errs = [l for l in lines if re.search(r"\b(error|exception|fail|fatal|panic|oomkilled|crashloop)", l, re.I)]
        out = [f"He analizado la entrada ({len(lines)} líneas)."]
        if errs:
            out.append(f"Hay {len(errs)} líneas con errores; la primera relevante es:\n  {errs[0].strip()[:200]}")
            if re.search(r"oom|137", stdin, re.I):
                out.append("Parece un OOMKilled: revisa resources.limits.memory frente al consumo real (kubectl top pod) antes de subir el límite.")
            elif re.search(r"connection refused|timeout", stdin, re.I):
                out.append("Apunta a un problema de conectividad: comprueba el Service/endpoints y las NetworkPolicies.")
            else:
                out.append("Sugerencia: reproduce el fallo localmente y añade un test que lo cubra antes de corregirlo.")
        else:
            out.append("No veo errores evidentes en la entrada.")
        return join(out)
    if re.search(r"\b(test|tests|prueba|pruebas|pytest|junit)\b", low):
        return _run_tests_summary(sess, root)
    if re.search(r"(review|revisa|diff|cambios)", low):
        repo = gitsim.load(sess, root) if gitsim.find_root(sess) else None
        if not repo:
            return "Este directorio no es un repositorio git; no hay diff que revisar."
        head = gitsim.commit_tree(repo, gitsim.head_commit(repo))
        wt = gitsim.work_tree(sess.vfs, root)
        changed = sorted({k for k in set(head) | set(wt) if head.get(k) != wt.get(k)})
        if not changed:
            return "No hay cambios sin commitear respecto a HEAD. Nada que revisar."
        out = [f"Revisión de {len(changed)} fichero(s) modificados:"]
        for f in changed[:10]:
            new = wt.get(f, "")
            notes = []
            if re.search(r"(password|secret|api[_-]?key|token)\s*[=:]\s*['\"][^'\"]+['\"]", new, re.I):
                notes.append("posible secreto en claro (muévelo a un secreto/variable de entorno)")
            if re.search(r"\bprint\(|console\.log\(|var_dump\(|System\.out\.println", new):
                notes.append("trazas de depuración")
            if "TODO" in new:
                notes.append("TODO pendiente")
            if f not in head:
                notes.append("fichero nuevo")
            elif f not in wt:
                notes.append("fichero borrado")
            out.append(f"  - {f}: " + (", ".join(notes) if notes else "sin observaciones; asegúrate de que hay tests que cubran el cambio"))
        return join(out)
    if re.search(r"(explica|explain|resume|summari|qué hace|what does|overview|describe)", low):
        stack = _detect_stack(sess, root)
        files = [x for x in sess.vfs.walk(root) if sess.vfs.isfile(x) and "/.git/" not in x and "/node_modules/" not in x and "/.venv/" not in x]
        out = [f"`{posixpath.basename(root)}` contiene {len(files)} ficheros. Stack detectado: {', '.join(s for s, _ in stack) or 'no reconocido'}."]
        for f in files:
            if f.endswith(".py") and "fastapi" in sess.vfs.read(f).lower():
                routes = re.findall(r"@\w+\.(get|post|put|delete|patch)\(\"([^\"]+)\"", sess.vfs.read(f))
                if routes:
                    out.append("Endpoints FastAPI: " + ", ".join(f"{m.upper()} {r}" for m, r in routes))
            if f.endswith("Controller.java"):
                out.append("Controlador REST: " + posixpath.basename(f))
        for s, cmds in stack:
            out.append(f"Para {s}: " + " → ".join(f"`{c}`" for c in cmds[:3]))
        return join(out)
    return (f"Entendido. He leído el contexto de ~/{rel}. Propuesta:\n  1. Localizar el código afectado y escribir primero un test que reproduzca el requisito.\n"
            f"  2. Implementar el cambio mínimo.\n  3. Ejecutar los tests y la build ({', '.join(c[1][min(1, len(c[1]) - 1)] for c in _detect_stack(sess, root)) or 'según el stack'}).\n"
            "(simulador: Claude Code está simulado; las respuestas son orientativas y no modifican el código salvo /init)")


@soft_command("claude", help="Claude Code CLI (simulado): -p/--print, /init, mcp, config, doctor", area=A_DEV,
              usage='claude --version | claude -p "explica este repo" | claude -p "ejecuta los tests" | claude -p "/init" | cat error.log | claude -p "analiza" | claude mcp list')
def claude(sess, args, stdin):
    ensure_repos(sess)
    if args and args[0] in ("mcp", "config"):
        return _claude_admin(sess, list(args))
    pos, o, _ = parse_flags(args, values={"output-format": ["--output-format"], "model": ["--model"], "max-turns": ["--max-turns"],
                                          "allowedTools": ["--allowedTools", "--allowed-tools"], "permission-mode": ["--permission-mode"],
                                          "append-system-prompt": ["--append-system-prompt"]},
                            bools={"p": ["-p", "--print"], "v": ["-v", "--version"], "c": ["-c", "--continue"], "verbose": ["--verbose"],
                                   "dangerously": ["--dangerously-skip-permissions"], "r": ["-r", "--resume"]}, cmd="claude")
    if o["v"]:
        return f"{CLAUDE_VERSION} (Claude Code)"
    st = _claude_state(sess)
    return _claude_main(sess, pos, o, st, stdin)


def _claude_state(sess):
    return sess.state.setdefault("claude", {"mcp": {}, "config": {"theme": "dark", "autoUpdates": True}, "sessions": 0})


def _claude_admin(sess, pos):
    st = _claude_state(sess)
    if pos[0] == "mcp":
        sub = pos[1] if len(pos) > 1 else "list"
        if sub == "list":
            if not st["mcp"]:
                return "No MCP servers configured. Use `claude mcp add` to add a server."
            return "Checking MCP server health...\n\n" + join(f"{n}: {c} - ✓ Connected" for n, c in st["mcp"].items())
        if sub == "add":
            if len(pos) < 4:
                raise Fail("error: missing required argument 'name' / 'commandOrUrl'\nUsage: claude mcp add [options] <name> <commandOrUrl> [args...]", 1)
            st["mcp"][pos[2]] = " ".join(pos[3:])
            sess.save()
            return f"Added stdio MCP server {pos[2]} with command: {' '.join(pos[3:])} to local config"
        if sub in ("remove", "rm"):
            if len(pos) < 3 or pos[2] not in st["mcp"]:
                raise Fail(f"No MCP server found with name: {pos[2] if len(pos) > 2 else ''}", 1)
            st["mcp"].pop(pos[2])
            sess.save()
            return f"Removed MCP server {pos[2]} from local config"
        if sub == "get":
            n = pos[2] if len(pos) > 2 else ""
            if n not in st["mcp"]:
                raise Fail(f"No MCP server found with name: {n}", 1)
            return f"{n}:\n  Scope: Local config (private to you in this project)\n  Type: stdio\n  Command: {st['mcp'][n]}"
        raise Fail(f"error: unknown command '{sub}'", 1)
    sub = pos[1] if len(pos) > 1 else "list"
    if sub == "list":
        return json.dumps(st["config"], indent=2)
    if sub == "get" and len(pos) > 2:
        return json.dumps(st["config"].get(pos[2]))
    if sub == "set" and len(pos) > 3:
        st["config"][pos[2]] = pos[3]
        sess.save()
        return ""
    raise Fail("Usage: claude config get|set|list [key] [value]", 1)


def _claude_main(sess, pos, o, st, stdin):
    if pos and pos[0] == "doctor":
        return f"\n Diagnostics\n └ Currently running: npm-global ({CLAUDE_VERSION})\n └ Path: /usr/local/bin/claude\n └ Config install method: global\n └ Search: OK (bundled)\n"
    if pos and pos[0] == "update":
        return f"Current version: {CLAUDE_VERSION}\nChecking for updates...\nClaude Code is up to date ({CLAUDE_VERSION})"
    if pos and pos[0] in ("login", "/login"):
        st["logged_in"] = True
        sess.save()
        return "Login successful. (simulador)"
    prompt = " ".join(pos)
    if not o["p"]:
        if sess.interactive and not prompt:
            print(f"╭───────────────────────────────────────────────────╮\n│ ✻ Welcome to Claude Code! (simulado)              │\n│   cwd: {sess.cwd[:43]:<43}│\n╰───────────────────────────────────────────────────╯\n  /init para crear CLAUDE.md, /exit para salir")
            while True:
                try:
                    line = sess.readline("> ")
                except EOFError:
                    break
                if line.strip() in ("/exit", "exit", "/quit"):
                    break
                if line.strip():
                    print("⏺ " + claude_answer(sess, line).replace("\n", "\n  "))
            return ""
        if not prompt and not stdin:
            raise Fail("Error: Input must be provided either through stdin or as a prompt argument when using --print\n(simulador: usa claude -p \"...\")", 1)
    if not prompt and not stdin.strip():
        raise Fail("Error: Input must be provided either through stdin or as a prompt argument when using --print", 1)
    st["sessions"] += 1
    sess.save()
    text = claude_answer(sess, prompt, stdin if o["p"] or stdin else "")
    if o["output-format"] in ("json", "stream-json"):
        usage = {"input_tokens": 1200 + len(prompt) * 3, "output_tokens": 40 + len(text) // 4, "cache_read_input_tokens": 9800}
        payload = {"type": "result", "subtype": "success", "is_error": False, "duration_ms": random.randint(2500, 9000), "num_turns": 1 + text.count("He ejecutado"),
                   "result": text, "session_id": str(uuid.UUID(sha(prompt + str(st["sessions"]), 32))), "total_cost_usd": round(0.003 + len(text) / 400000, 4), "usage": usage}
        return json.dumps(payload) if o["output-format"] == "json" else json.dumps({"type": "system", "subtype": "init"}) + "\n" + json.dumps(payload)
    return text


# ====================================================================== ruff (lint mínimo de Python)
@soft_command("ruff", help="Linter de Python (ruff check: imports sin usar F401, sintaxis E999)", area=A_DEV, usage="ruff check . | ruff check app --fix | ruff --version")
def ruff(sess, args, stdin):
    import ast
    _need_pkg(sess, "ruff", "ruff")
    if args and args[0] in ("--version", "-V"):
        return f"ruff {env_pkgs(sess)['ruff']}"
    if not args or args[0] not in ("check", "format"):
        raise Fail("error: unrecognized subcommand (usa 'ruff check')", 2)
    if args[0] == "format":
        return "N files left unchanged".replace("N", str(len(collect_files(sess, sess.cwd))))
    fix = "--fix" in args
    targets = [a for a in args[1:] if not a.startswith("-")] or ["."]
    issues = []
    for t in targets:
        p = sess.path(t)
        paths = [p] if sess.vfs.isfile(p) else [x for x in collect_files(sess, p) if x.endswith(".py")]
        for f in paths:
            text = sess.vfs.read(f)
            rel = posixpath.relpath(f, sess.cwd)
            try:
                tree = ast.parse(text)
            except SyntaxError as e:
                issues.append(f"{rel}:{e.lineno}:{e.offset or 1}: E999 SyntaxError: {e.msg}")
                continue
            used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
            exported = posixpath.basename(f) == "__init__.py"
            unused = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)) and not exported:
                    for a in node.names:
                        nm = (a.asname or a.name).split(".")[0]
                        if nm not in used and nm != "*":
                            unused.append((node.lineno, a.name, nm))
            if fix and unused:
                lines = text.splitlines(True)
                for ln, full, nm in sorted(unused, reverse=True):
                    line = lines[ln - 1]
                    new = re.sub(rf",\s*{re.escape(nm)}\b|\b{re.escape(nm)}\s*,\s*", "", line)
                    lines[ln - 1] = "" if new == line else new
                _w(sess, f, "".join(lines))
                continue
            issues += [f"{rel}:{ln}:1: F401 [*] `{full}` imported but unused" for ln, full, _ in unused]
    if issues:
        return Result(join(issues) + f"\nFound {len(issues)} error{'s' if len(issues) > 1 else ''}.\n[*] fixable with the `--fix` option.", "", 1)
    return "All checks passed!"
