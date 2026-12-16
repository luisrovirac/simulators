"""Contenido de ficheros iniciales: repos de código y manifiestos Kustomize."""

PHP_FILES = {
    "composer.json": """{
    "name": "tienda/php-api",
    "type": "project",
    "require": {
        "php": "^8.3",
        "laravel/framework": "^11.0",
        "predis/predis": "^2.2",
        "php-amqplib/php-amqplib": "^3.6"
    },
    "require-dev": {
        "phpunit/phpunit": "^11.0",
        "phpstan/phpstan": "^1.10",
        "squizlabs/php_codesniffer": "^3.9",
        "vimeo/psalm": "^5.23",
        "phpmd/phpmd": "^2.15"
    },
    "autoload": { "psr-4": { "App\\\\": "src/" } },
    "scripts": { "test": "phpunit", "analyse": "phpstan analyse src --level=6" }
}
""",
    "composer.lock": '{"_readme": ["This file locks the dependencies"], "content-hash": "4f1c2e9b", "packages": []}\n',
    "phpunit.xml": """<?xml version="1.0" encoding="UTF-8"?>
<phpunit bootstrap="vendor/autoload.php" colors="true">
  <testsuites>
    <testsuite name="Unit"><directory>tests/Unit</directory></testsuite>
  </testsuites>
</phpunit>
""",
    "phpstan.neon": "parameters:\n    level: 6\n    paths:\n        - src\n",
    "Dockerfile": """FROM php:8.3-fpm AS base
WORKDIR /var/www/html
RUN apt-get update && apt-get install -y libzip-dev && docker-php-ext-install pdo_mysql zip opcache
COPY --from=composer:2 /usr/bin/composer /usr/bin/composer
COPY composer.json composer.lock ./
RUN composer install --no-dev --no-scripts --prefer-dist --no-interaction
COPY . .
USER www-data
EXPOSE 8080
CMD ["php-fpm"]
""",
    "src/Services/PriceCalculator.php": """<?php

declare(strict_types=1);

namespace App\\Services;

final class PriceCalculator
{
    public function __construct(private float $taxRate = 0.21)
    {
    }

    /** @param array<int, array{price: float, qty: int}> $items */
    public function total(array $items, float $discount = 0.0): float
    {
        $subtotal = $this->subtotal($items);
        $tax = ($subtotal - $discount) * $this->taxRate;
        return round($subtotal - $discount + $tax, 2);
    }

    /** @param array<int, array{price: float, qty: int}> $items */
    private function subtotal(array $items): float
    {
        $sum = 0.0;
        foreach ($items as $item) {
            $sum += $item['price'] * $item['qty'];
        }
        return $sum;
    }
}
""",
    "src/Http/Controllers/OrderController.php": """<?php

declare(strict_types=1);

namespace App\\Http\\Controllers;

use App\\Services\\PriceCalculator;

final class OrderController
{
    public function __construct(private PriceCalculator $calculator)
    {
    }

    /** @param array<string, mixed> $request */
    public function store(array $request): array
    {
        $total = $this->calculator->total($request['items'], (float) ($request['discount'] ?? 0));
        return ['status' => 'created', 'total' => $total];
    }
}
""",
    "tests/Unit/PriceCalculatorTest.php": """<?php

declare(strict_types=1);

use App\\Services\\PriceCalculator;
use PHPUnit\\Framework\\TestCase;

final class PriceCalculatorTest extends TestCase
{
    public function testTotalWithTax(): void
    {
        $calc = new PriceCalculator(0.21);
        $this->assertEquals(121.0, $calc->total([['price' => 50.0, 'qty' => 2]]));
    }

    public function testTotalWithDiscount(): void
    {
        $calc = new PriceCalculator(0.21);
        $this->assertEquals(108.9, $calc->total([['price' => 50.0, 'qty' => 2]], 10.0));
    }
}
""",
    ".github/workflows/ci.yml": """name: php-api-ci
on:
  push:
    branches: [main]
env:
  IMAGE: registry.tienda.io/php-api
jobs:
  test:
    steps:
      - name: Install dependencies
        run: composer install --no-interaction --prefer-dist
      - name: Coding standard (PSR-12)
        run: vendor/bin/phpcs --standard=PSR12 src
      - name: Static analysis
        run: vendor/bin/phpstan analyse src --level=6
      - name: Unit tests
        run: vendor/bin/phpunit
  build:
    needs: test
    steps:
      - name: Build image
        run: docker build -t $IMAGE:${GITHUB_SHA::7} .
      - name: Push image
        run: docker push $IMAGE:${GITHUB_SHA::7}
  deploy-dev:
    needs: build
    steps:
      - name: Deploy to aks-dev with kustomize
        run: |
          cd ~/repos/platform-k8s/overlays/aks-dev
          kustomize edit set image registry.tienda.io/php-api=registry.tienda.io/php-api:${GITHUB_SHA::7}
          kubectl --context aks-dev apply -k .
          kubectl --context aks-dev -n backend rollout status deployment/php-api --timeout=120s
""",
    "README.md": "# php-api\n\nBackend PHP (Laravel) de la tienda. Pipeline: composer -> phpcs -> phpstan -> phpunit -> docker build/push -> deploy dev.\n",
}

GO_ORDERS_FILES = {
    "go.mod": "module github.com/tienda/go-orders\n\ngo 1.22\n\nrequire (\n\tgithub.com/rabbitmq/amqp091-go v1.9.0\n\tgo.mongodb.org/mongo-driver v1.15.0\n)\n",
    "go.sum": "github.com/rabbitmq/amqp091-go v1.9.0 h1:qrQtyzB4H8BQgEuJwhmVQqVHB9O4+MNDJCCAcpc3Aoo=\n",
    "main.go": """package main

import (
\t"log/slog"
\t"net/http"
\t"os"
)

func main() {
\tcfg, err := LoadConfig()
\tif err != nil {
\t\tslog.Error("config error", "err", err)
\t\tos.Exit(1)
\t}
\thttp.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusOK) })
\tslog.Info("listening", "addr", cfg.Addr)
\tif err := http.ListenAndServe(cfg.Addr, nil); err != nil {
\t\tslog.Error("server stopped", "err", err)
\t}
}
""",
    "config.go": """package main

import (
\t"errors"
\t"os"
)

type Config struct {
\tAddr     string
\tAMQPURL  string
\tMongoURI string
}

func LoadConfig() (Config, error) {
\tcfg := Config{Addr: ":8080", AMQPURL: os.Getenv("AMQP_URL"), MongoURI: os.Getenv("MONGO_URI")}
\tif cfg.AMQPURL == "" {
\t\treturn cfg, errors.New("required key AMQP_URL missing value")
\t}
\treturn cfg, nil
}
""",
    "order.go": """package main

type Item struct {
\tSKU   string
\tPrice int64 // céntimos
\tQty   int64
}

// OrderTotal devuelve el total en céntimos.
func OrderTotal(items []Item) int64 {
\tvar total int64
\tfor _, it := range items {
\t\ttotal += it.Price * it.Qty
\t}
\treturn total
}
""",
    "order_test.go": """package main

import "testing"

func TestOrderTotal(t *testing.T) {
\tgot := OrderTotal([]Item{{"A", 1250, 2}, {"B", 500, 1}})
\tif got != 3000 {
\t\tt.Fatalf("OrderTotal() = %d, want 3000", got)
\t}
}
""",
    "Dockerfile": """FROM golang:1.22-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -o /out/app .

FROM alpine:3.20
COPY --from=build /out/app /app
USER 65532
ENTRYPOINT ["/app"]
""",
    "Makefile": """.PHONY: build test lint fmt vet docker
build:
\tgo build -o bin/app .
test:
\tgo test ./... -race -cover
lint:
\tgolangci-lint run ./...
fmt:
\tgofmt -l -w .
vet:
\tgo vet ./...
docker:
\tdocker build -t registry.tienda.io/go-orders:dev .
""",
    ".github/workflows/ci.yml": """name: go-orders-ci
on:
  push:
    branches: [main]
env:
  IMAGE: registry.tienda.io/go-orders
jobs:
  test:
    steps:
      - name: Format check
        run: test -z "$(gofmt -l .)"
      - name: Vet
        run: go vet ./...
      - name: Lint
        run: golangci-lint run ./...
      - name: Tests
        run: go test ./... -race -cover
  build:
    needs: test
    steps:
      - name: Build and push
        run: |
          docker build -t $IMAGE:${GITHUB_SHA::7} .
          docker push $IMAGE:${GITHUB_SHA::7}
  deploy-dev:
    needs: build
    steps:
      - name: Deploy to gke-dev
        run: |
          cd ~/repos/platform-k8s/overlays/gke-dev
          kustomize edit set image registry.tienda.io/go-orders=registry.tienda.io/go-orders:${GITHUB_SHA::7}
          kubectl --context gke-dev apply -k .
""",
}

GO_PAYMENTS_FILES = {
    "go.mod": "module github.com/tienda/go-payments\n\ngo 1.22\n\nrequire github.com/rabbitmq/amqp091-go v1.9.0\n",
    "go.sum": "github.com/rabbitmq/amqp091-go v1.9.0 h1:qrQtyzB4H8BQgEuJwhmVQqVHB9O4+MNDJCCAcpc3Aoo=\n",
    "main.go": """package main

import (
\t"log/slog"
\t"net/http"
\t"os"
)

func main() {
\tif os.Getenv("AMQP_URL") == "" {
\t\tslog.Error("config error", "err", "required key AMQP_URL missing value")
\t\tos.Exit(1)
\t}
\thttp.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusOK) })
\t_ = http.ListenAndServe(":8080", nil)
}
""",
    "payment.go": """package main

// Fee calcula la comisión en céntimos (1.5% redondeado al alza).
func Fee(amount int64) int64 {
\tfee := amount * 15 / 1000
\tif amount*15%1000 != 0 {
\t\tfee++
\t}
\treturn fee
}
""",
    "payment_test.go": """package main

import "testing"

func TestFee(t *testing.T) {
\tcases := map[int64]int64{1000: 15, 1001: 16, 0: 0}
\tfor in, want := range cases {
\t\tif got := Fee(in); got != want {
\t\t\tt.Errorf("Fee(%d) = %d, want %d", in, got, want)
\t\t}
\t}
}
""",
    "Dockerfile": GO_ORDERS_FILES["Dockerfile"],
    "Makefile": GO_ORDERS_FILES["Makefile"].replace("go-orders", "go-payments"),
    ".github/workflows/ci.yml": GO_ORDERS_FILES[".github/workflows/ci.yml"].replace("go-orders", "go-payments"),
}

WEBAPP_FILES = {
    "package.json": """{
  "name": "webapp",
  "version": "3.2.0",
  "private": true,
  "scripts": {
    "dev": "vite",
    "build": "vite build",
    "test": "vitest run",
    "lint": "eslint src"
  },
  "dependencies": { "vue": "^3.4.21", "axios": "^1.6.8" },
  "devDependencies": { "vite": "^5.2.0", "vitest": "^1.5.0", "eslint": "^8.57.0" }
}
""",
    "package-lock.json": '{"name": "webapp", "version": "3.2.0", "lockfileVersion": 3, "packages": {}}\n',
    "vite.config.js": "import { defineConfig } from 'vite'\nexport default defineConfig({ build: { outDir: 'dist' } })\n",
    "src/main.js": "import { createApp } from 'vue'\nimport App from './App.vue'\n\ncreateApp(App).mount('#app')\n",
    "src/api.js": "import axios from 'axios'\n\nexport const api = axios.create({ baseURL: import.meta.env.VITE_API_URL })\n\nexport async function getProducts() {\n  const { data } = await api.get('/api/products')\n  return data\n}\n",
    "src/App.vue": "<template><main id=\"app\"><h1>Tienda</h1></main></template>\n",
    "tests/api.test.js": "import { describe, it, expect } from 'vitest'\ndescribe('api', () => { it('exports getProducts', () => { expect(true).toBe(true) }) })\n",
    "Dockerfile": """FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.25-alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
""",
    ".github/workflows/ci.yml": """name: webapp-ci
on:
  push:
    branches: [main]
env:
  IMAGE: registry.tienda.io/webapp
jobs:
  test:
    steps:
      - name: Install
        run: npm ci
      - name: Lint
        run: npm run lint
      - name: Test
        run: npm test
      - name: Build
        run: npm run build
  build:
    needs: test
    steps:
      - name: Image
        run: |
          docker build -t $IMAGE:${GITHUB_SHA::7} .
          docker push $IMAGE:${GITHUB_SHA::7}
""",
}


def _deploy_yaml(name, ns, image, port, cfg, secret, req_mem, lim_mem, req_cpu, lim_cpu, replicas=1):
    return f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: {name}
  namespace: {ns}
  labels:
    app: {name}
spec:
  replicas: {replicas}
  selector:
    matchLabels:
      app: {name}
  template:
    metadata:
      labels:
        app: {name}
    spec:
      containers:
        - name: {name}
          image: {image}
          ports:
            - containerPort: {port}
          envFrom:
            - configMapRef:
                name: {cfg}
            - secretRef:
                name: {secret}
          resources:
            requests:
              cpu: {req_cpu}
              memory: {req_mem}
            limits:
              cpu: {lim_cpu}
              memory: {lim_mem}
"""


def _svc_yaml(name, ns, port, target):
    return f"""apiVersion: v1
kind: Service
metadata:
  name: {name}
  namespace: {ns}
spec:
  selector:
    app: {name}
  ports:
    - port: {port}
      targetPort: {target}
"""


# ---------------------------------------------------------------------------
# Repo platform-k8s: base por proveedor + un overlay por clúster (aks-dev, gke-prod, ...)
# ---------------------------------------------------------------------------
APP_VERSIONS = {
    "php-api": {"dev": "1.9.1", "pre": "1.9.0", "prod": "1.8.2"},
    "webapp": {"dev": "3.2.0", "pre": "3.2.0", "prod": "3.2.0"},
    "go-orders": {"dev": "2.3.1", "pre": "2.3.1", "prod": "2.3.1"},
    "go-payments": {"dev": "2.3.5", "pre": "2.3.5", "prod": "2.3.5"},
}
REPLICAS = {
    "php-api": {"dev": 1, "pre": 2, "prod": 3},
    "webapp": {"dev": 1, "pre": 1, "prod": 2},
    "go-orders": {"dev": 1, "pre": 2, "prod": 3},
    "go-payments": {"dev": 1, "pre": 2, "prod": 2},
}
APP_ENV = {"dev": "development", "pre": "staging", "prod": "production"}
LOG_LEVEL = {"dev": "debug", "pre": "info", "prod": "warning"}
PHP_LIMIT = {"dev": "512Mi", "pre": "512Mi", "prod": "768Mi"}

PLATFORM_BASE = {
    "README.md": """# platform-k8s

Manifiestos de la plataforma gestionados con Kustomize.

    base/aks/        php-api (backend PHP) + webapp
    base/gke/        go-orders + go-payments (microservicios Go)
    overlays/<ctx>/  un overlay por clúster: aks-dev, aks-pre, aks-prod, gke-dev, gke-pre, gke-prod

Previsualizar:   kustomize build overlays/aks-prod
Diff:            kubectl --context aks-prod diff -k overlays/aks-prod
Aplicar:         kubectl --context aks-prod apply -k overlays/aks-prod
""",
    "base/aks/kustomization.yaml": """apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - php-api/deployment.yaml
  - php-api/service.yaml
  - webapp/deployment.yaml
  - webapp/service.yaml
""",
    "base/aks/php-api/deployment.yaml": _deploy_yaml("php-api", "backend", "registry.tienda.io/php-api:1.8.2", 8080,
                                                     "php-api-config", "php-api-secrets", "256Mi", "512Mi", "250m", "1"),
    "base/aks/php-api/service.yaml": _svc_yaml("php-api", "backend", 80, 8080),
    "base/aks/webapp/deployment.yaml": """apiVersion: apps/v1
kind: Deployment
metadata:
  name: webapp
  namespace: web
  labels:
    app: webapp
spec:
  replicas: 1
  selector:
    matchLabels:
      app: webapp
  template:
    metadata:
      labels:
        app: webapp
    spec:
      containers:
        - name: webapp
          image: registry.tienda.io/webapp:3.2.0
          ports:
            - containerPort: 80
          resources:
            requests:
              cpu: 50m
              memory: 64Mi
            limits:
              cpu: 200m
              memory: 128Mi
""",
    "base/aks/webapp/service.yaml": _svc_yaml("webapp", "web", 80, 80),
    "base/gke/kustomization.yaml": """apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - go-orders/deployment.yaml
  - go-payments/deployment.yaml
""",
    "base/gke/go-orders/deployment.yaml": _deploy_yaml("go-orders", "microservices", "registry.tienda.io/go-orders:2.3.1", 8080,
                                                       "go-orders-config", "go-orders-secrets", "128Mi", "256Mi", "100m", "500m"),
    "base/gke/go-payments/deployment.yaml": _deploy_yaml("go-payments", "microservices", "registry.tienda.io/go-payments:2.3.5", 8080,
                                                         "go-payments-config", "go-payments-secrets", "128Mi", "256Mi", "100m", "500m"),
}


def overlay(provider, env):
    d = f"overlays/{provider}-{env}"
    if provider == "aks":
        return {
            f"{d}/kustomization.yaml": f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
# Overlay para el clúster {provider}-{env}. Aplicar SOLO con el contexto {provider}-{env}.
resources:
  - ../../base/aks
labels:
  - pairs:
      env: {env}
images:
  - name: registry.tienda.io/php-api
    newTag: {APP_VERSIONS['php-api'][env]}
  - name: registry.tienda.io/webapp
    newTag: {APP_VERSIONS['webapp'][env]}
replicas:
  - name: php-api
    count: {REPLICAS['php-api'][env]}
  - name: webapp
    count: {REPLICAS['webapp'][env]}
configMapGenerator:
  - name: php-api-config
    namespace: backend
    literals:
      - APP_ENV={APP_ENV[env]}
      - LOG_LEVEL={LOG_LEVEL[env]}
      - DB_HOST=mysql.data.svc.cluster.local
      - DB_DATABASE=tienda
      - DB_USERNAME=app
      - REDIS_HOST=redis.data.svc.cluster.local
generatorOptions:
  disableNameSuffixHash: true
patches:
  - path: php-api-resources.yaml
""",
            f"{d}/php-api-resources.yaml": f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: php-api
  namespace: backend
spec:
  template:
    spec:
      containers:
        - name: php-api
          resources:
            limits:
              memory: {PHP_LIMIT[env]}
""",
        }
    return {
        f"{d}/kustomization.yaml": f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
# Overlay para el clúster {provider}-{env}. Aplicar SOLO con el contexto {provider}-{env}.
resources:
  - ../../base/gke
labels:
  - pairs:
      env: {env}
images:
  - name: registry.tienda.io/go-orders
    newTag: {APP_VERSIONS['go-orders'][env]}
  - name: registry.tienda.io/go-payments
    newTag: {APP_VERSIONS['go-payments'][env]}
replicas:
  - name: go-orders
    count: {REPLICAS['go-orders'][env]}
  - name: go-payments
    count: {REPLICAS['go-payments'][env]}
configMapGenerator:
  - name: go-orders-config
    namespace: microservices
    literals:
      - LOG_LEVEL={LOG_LEVEL[env]}
      - MONGO_URI=mongodb://mongodb.data.svc.cluster.local:27017/orders
  - name: go-payments-config
    namespace: microservices
    literals:
      - LOG_LEVEL={LOG_LEVEL[env]}
generatorOptions:
  disableNameSuffixHash: true
""",
    }


def platform_files():
    files = dict(PLATFORM_BASE)
    for prov in ("aks", "gke"):
        for env in ("dev", "pre", "prod"):
            files.update(overlay(prov, env))
    return files
