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


# ============================================================================ IaC: Terraform
# Repositorio ~/repos/infra-terraform (lo siembra cmds/iac.py de forma perezosa).
INFRA_TF_FILES = {
    "README.md": """# infra-terraform

Infraestructura de la tienda como código (Terraform >= 1.6).

```
modules/
  aks/   Clúster AKS + node pool de usuario (azurerm)
  gke/   Clúster GKE privado + node pool (google)
  vpc/   VPC AWS con subredes públicas/privadas (aws)
  eks/   Clúster EKS + managed node group (aws)
envs/
  dev/      Azure dev    (backend local)                  -> todavía NO aplicado
  prod/     Azure prod   (backend azurerm, estado remoto)  -> aplicado (¡cuidado!)
  aws-dev/  AWS dev      (backend local)                   -> no valida: revisa variables
  gcp-dev/  GCP dev      (backend local)
```

Flujo: `terraform init` -> `terraform fmt -check` -> `terraform validate` -> `terraform plan -out=tfplan` -> `terraform apply tfplan`.
En prod el estado es remoto y con bloqueo (state lock). No apliques en prod sin plan revisado.
""",
    ".gitignore": ".terraform/\n*.tfstate\n*.tfstate.*\n*.tfplan\ntfplan\ncrash.log\n",
    "modules/aks/variables.tf": """variable "name" {
  description = "Nombre del clúster AKS"
  type        = string
}

variable "location" {
  type    = string
  default = "westeurope"
}

variable "resource_group_name" {
  type = string
}

variable "subnet_id" {
  type = string
}

variable "kubernetes_version" {
  type    = string
  default = "1.29"
}

variable "system_node_count" {
  type    = number
  default = 2
}

variable "user_node_count" {
  type    = number
  default = 2
}

variable "vm_size" {
  type    = string
  default = "Standard_D4s_v5"
}

variable "log_analytics_workspace_id" {
  type    = string
  default = null
}

variable "tags" {
  type    = map(string)
  default = {}
}
""",
    "modules/aks/main.tf": """resource "azurerm_kubernetes_cluster" "this" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group_name
  dns_prefix          = var.name
  kubernetes_version  = var.kubernetes_version
  sku_tier            = "Standard"

  default_node_pool {
    name           = "system"
    vm_size        = var.vm_size
    node_count     = var.system_node_count
    vnet_subnet_id = var.subnet_id
  }

  identity {
    type = "SystemAssigned"
  }

  network_profile {
    network_plugin = "azure"
    network_policy = "calico"
  }

  tags = var.tags
}

resource "azurerm_kubernetes_cluster_node_pool" "user" {
  name                  = "user"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.this.id
  vm_size               = var.vm_size
  node_count            = var.user_node_count
  vnet_subnet_id        = var.subnet_id
  mode                  = "User"
  tags                  = var.tags
}
""",
    "modules/aks/outputs.tf": """output "id" {
  value = azurerm_kubernetes_cluster.this.id
}

output "name" {
  value = azurerm_kubernetes_cluster.this.name
}

output "fqdn" {
  value = azurerm_kubernetes_cluster.this.fqdn
}

output "kube_config_raw" {
  value     = azurerm_kubernetes_cluster.this.kube_config_raw
  sensitive = true
}
""",
    "modules/gke/variables.tf": """variable "name" {
  type = string
}

variable "project" {
  type = string
}

variable "region" {
  type    = string
  default = "europe-west1"
}

variable "node_count" {
  type    = number
  default = 2
}

variable "machine_type" {
  type    = string
  default = "e2-standard-4"
}
""",
    "modules/gke/main.tf": """resource "google_compute_network" "vpc" {
  name                    = "${var.name}-vpc"
  project                 = var.project
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "nodes" {
  name          = "${var.name}-nodes"
  project       = var.project
  region        = var.region
  network       = google_compute_network.vpc.id
  ip_cidr_range = "10.30.0.0/20"
}

resource "google_container_cluster" "this" {
  name                     = var.name
  project                  = var.project
  location                 = var.region
  network                  = google_compute_network.vpc.id
  subnetwork               = google_compute_subnetwork.nodes.id
  remove_default_node_pool = true
  initial_node_count       = 1

  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false
    master_ipv4_cidr_block  = "172.16.0.0/28"
  }
}

resource "google_container_node_pool" "default" {
  name       = "default-pool"
  project    = var.project
  location   = var.region
  cluster    = google_container_cluster.this.name
  node_count = var.node_count

  node_config {
    machine_type = var.machine_type
  }
}
""",
    "modules/gke/outputs.tf": """output "endpoint" {
  value = google_container_cluster.this.endpoint
}

output "name" {
  value = google_container_cluster.this.name
}
""",
    "modules/vpc/variables.tf": """variable "name" {
  type = string
}

variable "cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "azs" {
  type    = list(string)
  default = ["eu-west-1a", "eu-west-1b"]
}
""",
    "modules/vpc/main.tf": """resource "aws_vpc" "this" {
  cidr_block           = var.cidr
  enable_dns_hostnames = true
  tags = {
    Name = var.name
  }
}

resource "aws_subnet" "private" {
  count             = length(var.azs)
  vpc_id            = aws_vpc.this.id
  cidr_block        = cidrsubnet(var.cidr, 4, count.index)
  availability_zone = var.azs[count.index]
  tags = {
    Name                              = "${var.name}-private-${count.index}"
    "kubernetes.io/role/internal-elb" = "1"
  }
}

resource "aws_subnet" "public" {
  count                   = length(var.azs)
  vpc_id                  = aws_vpc.this.id
  cidr_block              = cidrsubnet(var.cidr, 4, count.index + 8)
  availability_zone       = var.azs[count.index]
  map_public_ip_on_launch = true
  tags = {
    Name = "${var.name}-public-${count.index}"
  }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
}
""",
    "modules/vpc/outputs.tf": """output "vpc_id" {
  value = aws_vpc.this.id
}

output "private_subnet_ids" {
  value = aws_subnet.private[*].id
}

output "public_subnet_ids" {
  value = aws_subnet.public[*].id
}
""",
    "modules/eks/variables.tf": """variable "name" {
  type = string
}

variable "kubernetes_version" {
  type    = string
  default = "1.29"
}

variable "subnet_ids" {
  type = list(string)
}

variable "desired_size" {
  type    = number
  default = 2
}
""",
    "modules/eks/main.tf": """resource "aws_iam_role" "cluster" {
  name = "${var.name}-cluster-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "eks.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role" "nodes" {
  name = "${var.name}-node-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_eks_cluster" "this" {
  name     = var.name
  version  = var.kubernetes_version
  role_arn = aws_iam_role.cluster.arn

  vpc_config {
    subnet_ids              = var.subnet_ids
    endpoint_public_access  = true
    endpoint_private_access = true
  }
}

resource "aws_eks_node_group" "default" {
  cluster_name    = aws_eks_cluster.this.name
  node_group_name = "default"
  node_role_arn   = aws_iam_role.nodes.arn
  subnet_ids      = var.subnet_ids
  instance_types  = ["m6i.large"]

  scaling_config {
    desired_size = var.desired_size
    min_size     = 1
    max_size     = 5
  }
}
""",
    "modules/eks/outputs.tf": """output "cluster_name" {
  value = aws_eks_cluster.this.name
}

output "endpoint" {
  value = aws_eks_cluster.this.endpoint
}
""",
    # ---------------------------------------------------------------- envs/dev (Azure, backend local)
    "envs/dev/versions.tf": """terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.100"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "azurerm" {
  features {}
}
""",
    "envs/dev/variables.tf": """variable "env" {
  description = "Entorno (dev, pre o prod)"
  type        = string

  validation {
    condition     = contains(["dev", "pre", "prod"], var.env)
    error_message = "env debe ser dev, pre o prod."
  }
}

variable "location" {
  type    = string
  default = "westeurope"
}

variable "aks_node_count" {
  type    = number
  default = 1
}

variable "owner" {
  type    = string
  default = "plataforma"
}
""",
    "envs/dev/main.tf": """locals {
  prefix = "tienda-${var.env}"
  tags = {
    env        = var.env
    owner      = var.owner
    managed_by = "terraform"
  }
}

resource "azurerm_resource_group" "main" {
  name     = "rg-${local.prefix}"
  location = var.location
  tags     = local.tags
}

resource "azurerm_virtual_network" "main" {
  name = "vnet-${local.prefix}"
  location = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  address_space = ["10.10.0.0/16"]
  tags = local.tags
}

resource "azurerm_subnet" "aks" {
  name                 = "snet-aks"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.10.0.0/20"]
}

resource "random_string" "sa" {
  length  = 6
  special = false
  upper   = false
}

resource "azurerm_storage_account" "logs" {
  name                     = "sttienda${var.env}${random_string.sa.result}"
  resource_group_name      = azurerm_resource_group.main.name
  location                 = azurerm_resource_group.main.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
  tags                     = local.tags
}

resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-${local.prefix}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

module "aks" {
  source = "../../modules/aks"

  name                       = "aks-${local.prefix}"
  location                   = var.location
  resource_group_name        = azurerm_resource_group.main.name
  subnet_id                  = azurerm_subnet.aks.id
  system_node_count          = var.aks_node_count
  user_node_count            = var.aks_node_count
  vm_size                    = "Standard_D2s_v5"
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  tags                       = local.tags
}
""",
    "envs/dev/outputs.tf": """output "resource_group" {
  value = azurerm_resource_group.main.name
}

output "aks_name" {
  value = module.aks.name
}

output "aks_fqdn" {
  value = module.aks.fqdn
}

output "kube_config" {
  value     = module.aks.kube_config_raw
  sensitive = true
}

output "storage_account" {
  value = azurerm_storage_account.logs.name
}
""",
    "envs/dev/terraform.tfvars": 'env      = "dev"\nlocation = "westeurope"\n',
    # ---------------------------------------------------------------- envs/prod (Azure, backend remoto)
    "envs/prod/versions.tf": """terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.100"
    }
  }

  backend "azurerm" {
    resource_group_name  = "rg-tienda-tfstate"
    storage_account_name = "sttiendatfstate"
    container_name       = "tfstate"
    key                  = "prod/infra.tfstate"
  }
}

provider "azurerm" {
  features {}
}
""",
    "envs/prod/variables.tf": """variable "location" {
  type    = string
  default = "westeurope"
}

variable "aks_node_count" {
  type    = number
  default = 3
}
""",
    "envs/prod/main.tf": """locals {
  tags = {
    env        = "prod"
    owner      = "plataforma"
    managed_by = "terraform"
  }
}

resource "azurerm_resource_group" "main" {
  name     = "rg-tienda-prod"
  location = var.location
  tags     = local.tags

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_virtual_network" "main" {
  name                = "vnet-tienda-prod"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  address_space       = ["10.20.0.0/16"]
  tags                = local.tags
}

resource "azurerm_subnet" "aks" {
  name                 = "snet-aks"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.20.0.0/20"]
}

# Grupo de recursos heredado: se creó a mano en el portal hace años.
# Para gestionarlo con Terraform hay que IMPORTARLO (terraform import o bloque import {}).
resource "azurerm_resource_group" "legacy" {
  name     = "rg-tienda-legacy"
  location = "westeurope"
  tags     = local.tags
}

module "aks" {
  source = "../../modules/aks"

  name                = "aks-tienda-prod"
  location            = var.location
  resource_group_name = azurerm_resource_group.main.name
  subnet_id           = azurerm_subnet.aks.id
  system_node_count   = var.aks_node_count
  user_node_count     = var.aks_node_count
  tags                = local.tags
}
""",
    "envs/prod/outputs.tf": """output "aks_name" {
  value = module.aks.name
}

output "aks_fqdn" {
  value = module.aks.fqdn
}
""",
    # ---------------------------------------------------------------- envs/aws-dev
    "envs/aws-dev/versions.tf": """terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
  }
}

provider "aws" {
  region = var.region
}
""",
    "envs/aws-dev/variables.tf": """variable "name" {
  type    = string
  default = "tienda-dev"
}
""",
    "envs/aws-dev/main.tf": """module "vpc" {
  source = "../../modules/vpc"

  name = var.name
  cidr = "10.40.0.0/16"
  azs  = ["${var.region}a", "${var.region}b"]
}

module "eks" {
  source = "../../modules/eks"

  name         = "eks-${var.name}"
  subnet_ids   = module.vpc.private_subnet_ids
  desired_size = 2
}

resource "aws_s3_bucket" "artifacts" {
  bucket = "${var.name}-artifacts"
}

resource "aws_security_group" "bastion" {
  name   = "${var.name}-bastion"
  vpc_id = module.vpc.vpc_id

  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
""",
    "envs/aws-dev/outputs.tf": """output "eks_endpoint" {
  value = module.eks.endpoint
}
""",
    # ---------------------------------------------------------------- envs/gcp-dev
    "envs/gcp-dev/versions.tf": """terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 5.30, < 6.0"
    }
  }
}

provider "google" {
  project = var.project
  region  = "europe-west1"
}
""",
    "envs/gcp-dev/variables.tf": """variable "project" {
  type    = string
  default = "tienda-dev-412010"
}
""",
    "envs/gcp-dev/main.tf": """module "gke" {
  source = "../../modules/gke"

  name       = "gke-tienda-dev"
  project    = var.project
  node_count = 1
}
""",
    "envs/gcp-dev/outputs.tf": """output "gke_endpoint" {
  value = module.gke.endpoint
}
""",
}


# ============================================================================ IaC: Ansible
ANSIBLE_OPS_FILES = {
    ".gitignore": "collections/ansible_collections/\n*.retry\n.vault_pass*\n__pycache__/\n",
    "README.md": """# ansible-ops

Automatización de los servidores Linux del laboratorio (ver `ssh <servidor>`).

```
ansible.cfg                     inventario por defecto, roles y colecciones locales
inventories/lab/hosts.ini       grupos web, app, db, oracle, sap; rhel y linux agrupan
inventories/lab/group_vars/     variables por grupo (db/vault.yml está cifrado con ansible-vault)
playbooks/site.yml              todo (common + web + db)
playbooks/common.yml            baseline: chrony, motd, paquetes base, usuario ops
playbooks/web.yml               nginx en los frontales
playbooks/db.yml                PostgreSQL (necesita la contraseña de vault)
playbooks/hardening.yml         sysctl + sshd (necesita la colección ansible.posix)
collections/requirements.yml    ansible-galaxy collection install -r collections/requirements.yml
```

Antes de empezar (una sola vez):

    ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519      # Ansible entra por SSH con tu clave
    # ansible.cfg usa vault_password_file = ~/.vault_pass.txt; la contraseña está en HashiCorp Vault
    # (ver ~/platform/README.md para VAULT_ADDR y el login userpass):
    vault kv get -field=password secret/ansible/vault > ~/.vault_pass.txt
    chmod 600 ~/.vault_pass.txt

Primeros pasos:

    cd ~/repos/ansible-ops
    ansible all -m ping                            # rhel9-app02 no responde: ¿qué harías?
    ansible-inventory --graph
    ansible-playbook playbooks/common.yml --check --diff
    ansible-playbook playbooks/common.yml          # y una segunda vez: changed=0 (idempotencia)
    ansible-vault view inventories/lab/group_vars/db/vault.yml
    ansible-lint

Ansible Automation Platform (AWX): ver ~/repos/ansible-ops/AAP.md
""",
    "ansible.cfg": """[defaults]
inventory = inventories/lab/hosts.ini
roles_path = roles
collections_path = ./collections
vault_password_file = ~/.vault_pass.txt
host_key_checking = False
retry_files_enabled = False
stdout_callback = default
forks = 10

[privilege_escalation]
become_method = sudo
""",
    "inventories/lab/hosts.ini": """# Inventario del laboratorio Linux
[web]
deb12-web01 ansible_host=10.20.0.15 ansible_user=admin

[app]
rhel9-app01 ansible_host=10.20.0.11
rhel9-app02 ansible_host=10.20.0.31

[db]
rhel8-db01 ansible_host=10.20.0.12

[oracle]
ol8-ora01 ansible_host=10.20.0.13

[sap]
sles15-sap01 ansible_host=10.20.0.14

[rhel:children]
app
db
oracle

[linux:children]
web
rhel
sap

[rhel:vars]
ansible_user=cloud-user
""",
    "inventories/lab/group_vars/all.yml": """---
ntp_servers:
  - 0.europe.pool.ntp.org
  - 1.europe.pool.ntp.org
ops_user: ops
base_packages:
  - vim
  - curl
  - tmux
motd_owner: Equipo Plataforma
""",
    "inventories/lab/group_vars/web.yml": """---
nginx_worker_processes: auto
nginx_server_name: www.tienda.example.com
nginx_upstream: 10.20.0.11:8080
""",
    "inventories/lab/group_vars/db/vars.yml": """---
pg_listen: "*"
pg_allowed_cidr: 10.20.0.0/24
pg_app_user: tienda
pg_app_password: "{{ vault_pg_app_password }}"
""",
    # inventories/lab/group_vars/db/vault.yml lo genera cmds/iac.py cifrado con la contraseña sembrada en Vault
    "inventories/lab/host_vars/rhel9-app01.yml": """---
motd_role: Servidor de aplicaciones (JBoss EAP)
""",
    "collections/requirements.yml": """---
collections:
  - name: ansible.posix
    version: ">=1.5.0"
  - name: community.general
    version: ">=8.0.0"
""",
    "playbooks/site.yml": """---
- import_playbook: common.yml
- import_playbook: web.yml
- import_playbook: db.yml
""",
    "playbooks/common.yml": """---
- name: Baseline común de servidores Linux
  hosts: linux
  become: true
  roles:
    - common
""",
    "playbooks/web.yml": """---
- name: Frontales web nginx
  hosts: web
  become: true
  roles:
    - nginx
""",
    "playbooks/db.yml": """---
- name: Servidores PostgreSQL
  hosts: db
  become: true
  roles:
    - postgresql
""",
    "playbooks/hardening.yml": """---
- name: Hardening de RHEL
  hosts: rhel
  become: true
  tasks:
    - name: Parámetros de red seguros
      ansible.posix.sysctl:
        name: "{{ item.name }}"
        value: "{{ item.value }}"
        sysctl_file: /etc/sysctl.d/90-hardening.conf
        reload: true
      loop:
        - { name: net.ipv4.conf.all.accept_redirects, value: "0" }
        - { name: net.ipv4.conf.all.send_redirects, value: "0" }
        - { name: net.ipv4.tcp_syncookies, value: "1" }

    - name: Prohibir login de root por SSH
      ansible.builtin.lineinfile:
        path: /etc/ssh/sshd_config
        regexp: '^#?PermitRootLogin'
        line: PermitRootLogin no
        validate: /usr/sbin/sshd -t -f %s
      notify: Reiniciar sshd

  handlers:
    - name: Reiniciar sshd
      ansible.builtin.service:
        name: sshd
        state: restarted
""",
    "roles/common/defaults/main.yml": """---
chrony_conf: /etc/chrony.conf
motd_role: Servidor Linux
""",
    "roles/common/tasks/main.yml": """---
- name: Paquetes base
  ansible.builtin.package:
    name: "{{ base_packages }}"
    state: present

- name: Ruta de chrony según la familia
  ansible.builtin.set_fact:
    chrony_conf: /etc/chrony/chrony.conf
    chrony_service: chrony
  when: ansible_os_family == "Debian"

- name: Configurar chrony
  ansible.builtin.template:
    src: chrony.conf.j2
    dest: "{{ chrony_conf }}"
    owner: root
    group: root
    mode: "0644"
  notify: Reiniciar chrony

- name: Mensaje del día
  ansible.builtin.template:
    src: motd.j2
    dest: /etc/motd
    mode: "0644"

- name: Usuario de operaciones
  ansible.builtin.user:
    name: "{{ ops_user }}"
    shell: /bin/bash
    groups: "{{ 'sudo' if ansible_os_family == 'Debian' else 'wheel' }}"
    append: true

- name: chrony arrancado y habilitado
  ansible.builtin.service:
    name: "{{ chrony_service | default('chronyd') }}"
    state: started
    enabled: true
""",
    "roles/common/handlers/main.yml": """---
- name: Reiniciar chrony
  ansible.builtin.service:
    name: "{{ chrony_service | default('chronyd') }}"
    state: restarted
""",
    "roles/common/templates/chrony.conf.j2": """# {{ ansible_managed | default('Gestionado por Ansible') }}
{% for server in ntp_servers %}
server {{ server }} iburst
{% endfor %}
driftfile /var/lib/chrony/drift
makestep 1.0 3
rtcsync
logdir /var/log/chrony
""",
    "roles/common/templates/motd.j2": """
  {{ inventory_hostname }} - {{ motd_role }}
  {{ ansible_distribution }} {{ ansible_distribution_version }} ({{ ansible_default_ipv4.address }})
  Responsable: {{ motd_owner }}. Acceso auditado.

""",
    "roles/nginx/defaults/main.yml": """---
nginx_worker_processes: auto
nginx_listen_port: 80
""",
    "roles/nginx/tasks/main.yml": """---
- name: Instalar nginx
  ansible.builtin.apt:
    name: nginx
    state: present
    update_cache: true

- name: Configuración global
  ansible.builtin.lineinfile:
    path: /etc/nginx/nginx.conf
    regexp: '^worker_processes'
    line: "worker_processes {{ nginx_worker_processes }};"
    create: true
    mode: "0644"
  notify: Recargar nginx

- name: Virtual host de la tienda
  ansible.builtin.template:
    src: tienda.conf.j2
    dest: /etc/nginx/sites-available/tienda.conf
    mode: "0644"
  notify: Recargar nginx

- name: Activar el virtual host
  ansible.builtin.file:
    src: /etc/nginx/sites-available/tienda.conf
    dest: /etc/nginx/sites-enabled/tienda.conf
    state: link

- name: nginx arrancado
  ansible.builtin.service:
    name: nginx
    state: started
    enabled: true
""",
    "roles/nginx/handlers/main.yml": """---
- name: Recargar nginx
  ansible.builtin.service:
    name: nginx
    state: reloaded
""",
    "roles/nginx/templates/tienda.conf.j2": """# {{ ansible_managed | default('Gestionado por Ansible') }}
upstream tienda_app {
    server {{ nginx_upstream }};
}

server {
    listen {{ nginx_listen_port }};
    server_name {{ nginx_server_name }};

    location / {
        proxy_pass http://tienda_app;
        proxy_set_header Host $host;
    }
}
""",
    "roles/nginx/meta/main.yml": """---
galaxy_info:
  role_name: nginx
  author: plataforma
  description: nginx para los frontales de la tienda
  min_ansible_version: "2.14"
  platforms:
    - name: Debian
      versions: [bookworm]
dependencies: []
""",
    "roles/postgresql/defaults/main.yml": """---
pg_version: 15
pg_data: /var/lib/pgsql/data
""",
    "roles/postgresql/tasks/main.yml": """---
- name: Instalar PostgreSQL
  ansible.builtin.dnf:
    name:
      - postgresql-server
      - python3-psycopg2
    state: present

- name: Inicializar el clúster de datos (solo la primera vez)
  ansible.builtin.command: postgresql-setup --initdb
  args:
    creates: "{{ pg_data }}/PG_VERSION"

- name: Acceso desde la red de aplicaciones
  ansible.builtin.template:
    src: pg_hba.conf.j2
    dest: "{{ pg_data }}/pg_hba.conf"
    owner: postgres
    group: postgres
    mode: "0600"
  notify: Recargar postgresql

- name: Contraseña de la aplicación (desde vault)
  ansible.builtin.copy:
    content: "{{ pg_app_user }}:{{ pg_app_password }}\\n"
    dest: /root/.pg_app_credentials
    mode: "0600"
  no_log: true

- name: PostgreSQL arrancado
  ansible.builtin.service:
    name: postgresql
    state: started
    enabled: true
""",
    "roles/postgresql/handlers/main.yml": """---
- name: Recargar postgresql
  ansible.builtin.service:
    name: postgresql
    state: reloaded
""",
    "roles/postgresql/templates/pg_hba.conf.j2": """# {{ ansible_managed | default('Gestionado por Ansible') }}
local   all   postgres                 peer
host    all   all       127.0.0.1/32   scram-sha-256
host    all   {{ pg_app_user }}  {{ pg_allowed_cidr }}  scram-sha-256
""",
}
