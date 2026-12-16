
A continuación encontrarás tres guías paso a paso, diseñadas para que puedas construir la plataforma descrita en la oferta de trabajo (Happydonia). Cada guía se enfoca en un proveedor cloud (Azure y Google Cloud) y en la metodología DevOps transversal, cubriendo los pilares de la oferta: **Kubernetes (AKS/GKE) con Kustomize, CI/CD para PHP/Go/webapps, bases de datos y colas (MySQL, MongoDB, Redis, RabbitMQ) y observabilidad con Grafana**.

---

### ☁️ Guía 1: Azure (Enfoque en AKS)

Esta guía asume que trabajas con **AKS (Azure Kubernetes Service)**. La oferta menciona "Cloud (idealmente Azure)", por lo que este es el camino más directo.

**Paso 1: Preparación del entorno y registro de contenedores**
1.  **Autenticación y registro de proveedores**: Inicia sesión con `az login` y registra los proveedores necesarios para AKS y Azure Container Registry (ACR).
2.  **Crear un Grupo de Recursos**: Un contenedor lógico para todos los recursos de la plataforma.
3.  **Crear un ACR**: Almacén de imágenes Docker. Será el origen de las imágenes que AKS desplegará.

**Paso 2: Creación del clúster AKS**
1.  **Crear el clúster**: Usa el comando `az aks create` con el número de nodos deseado (ej. `--node-count 3`). AKS gestiona el plano de control, tú los nodos.
2.  **Conectar `kubectl`**: Obtén las credenciales con `az aks get-credentials --resource-group <RG> --name <ClusterName>` para que tu `kubectl` local apunte al clúster.
3.  **Verificar**: Ejecuta `kubectl get nodes` para confirmar que los nodos están listos y conectados.

**Paso 3: Estrategia de configuración con Kustomize**
1.  **Estructura de directorios**: Crea una carpeta `base` (con los manifiestos YAML comunes: Deployment, Service) y carpetas `overlays/dev`, `overlays/pre`, `overlays/prod`.
2.  **Personalización por entorno**: En cada overlay, crea un `kustomization.yaml` que referencie la base y aplique **parches** específicos (ej. réplicas, límites de memoria, variables de entorno).
3.  **Despliegue**: Aplica la configuración con `kubectl apply -k overlays/prod/`.

**Paso 4: Pipelines de CI/CD (GitHub Actions o Azure DevOps)**
La oferta pide mejorar los pipelines para **PHP, Go y webapps**.
1.  **Integración con el repositorio**: Azure permite conectar tu clúster AKS a un repositorio de GitHub o Azure DevOps para crear un flujo de despliegue automático en cada commit.
2.  **Generación de Dockerfile**: Si tus aplicaciones no están contenedorizadas, la plataforma puede generar automáticamente un `Dockerfile` para **PHP, Go, Node.js**, entre otros.
3.  **Pipeline típico**:
    - **Build**: Compila el código (ej. `go build` para Go, `composer install` para PHP).
    - **Test**: Ejecuta pruebas unitarias (`phpunit`, `go test`).
    - **Docker Build & Push**: Construye la imagen y súbela al ACR.
    - **Deploy**: Aplica los manifiestos de Kustomize del entorno correspondiente.

**Paso 5: Servicios de datos gestionados (MySQL, MongoDB, Redis, RabbitMQ)**
En Azure, la opción más robusta es usar servicios gestionados (PaaS) para no operar la base de datos en el clúster:
- **Azure Database for MySQL**: Servicio gestionado para MySQL.
- **Azure Cache for Redis**: Servicio gestionado para Redis.
- **Para MongoDB y RabbitMQ**: Puedes usar **Azure Cosmos DB for MongoDB** (API compatible) y **Azure Service Bus** (como alternativa a RabbitMQ), o bien desplegarlos en el clúster usando **Operadores de Kubernetes** (ver Guía 3).
- **Conexión segura**: Almacena las cadenas de conexión en **Azure Key Vault** e inyéctalas como `Secret` en Kubernetes.

**Paso 6: Observabilidad con Grafana**
1.  **Azure Managed Grafana**: Azure ofrece una instancia gestionada de Grafana que se integra con **Azure Monitor** para métricas de infraestructura y logs de aplicaciones.
2.  **Alternativa auto-gestionada**: Si prefieres la pila open-source, despliega **Prometheus, Loki y Tempo** en el clúster (ver Guía 3) y conéctalos a Grafana.

---

### 🌩️ Guía 2: Google Cloud (Enfoque en GKE)

Google Cloud es una alternativa igualmente válida y muy madura para Kubernetes.

**Paso 1: Preparación del proyecto y registro de imágenes**
1.  **Habilitar APIs**: Activa las APIs de **Kubernetes Engine** y **Artifact Registry** en tu proyecto de Google Cloud.
2.  **Crear un repositorio en Artifact Registry**: Equivalente al ACR de Azure. Almacenará tus imágenes Docker.

**Paso 2: Creación del clúster GKE**
1.  **Crear el clúster**: Usa `gcloud container clusters create <nombre>` o el quickstart de la consola. GKE aprovisiona automáticamente la red VPC y las reglas de firewall para la comunicación interna.
2.  **Conectar `kubectl`**: `gcloud container clusters get-credentials <nombre>` para configurar el acceso.

**Paso 3: Estrategia de configuración con Kustomize**
- Idéntico al Paso 3 de la Guía de Azure. La estructura `base` + `overlays` y el uso de `kubectl apply -k` son **totalmente portables** entre AKS y GKE.

**Paso 4: Pipelines de CI/CD (Cloud Build o GitHub Actions)**
1.  **Cloud Build**: El servicio nativo de CI/CD de Google Cloud. Puedes definir un `cloudbuild.yaml` que ejecute los pasos de build, test, docker push a Artifact Registry y `kubectl apply -k` para el despliegue.
2.  **GitHub Actions**: También puedes usar GitHub Actions con los conectores oficiales de Google Cloud (`google-github-actions`).

**Paso 5: Servicios de datos gestionados**
- **Cloud SQL for MySQL**: Servicio gestionado para MySQL.
- **Memorystore for Redis**: Servicio gestionado para Redis.
- **Para MongoDB y RabbitMQ**: Puedes usar **MongoDB Atlas** (servicio gestionado externo) y desplegar RabbitMQ en GKE mediante el **RabbitMQ Cluster Operator**.

**Paso 6: Observabilidad con Grafana**
1.  **Google Cloud Managed Service for Prometheus**: Google ofrece una integración gestionada de Prometheus que puede servir como fuente de datos para Grafana.
2.  **Grafana**: Puedes usar **Grafana Cloud** o desplegar tu propia instancia en GKE.

---

### ⚙️ Guía 3: DevOps (Transversal a cualquier Cloud)

Esta guía cubre las prácticas y herramientas que aplicarás independientemente del proveedor.

**Paso 1: Contenerización y CI/CD para PHP, Go y Webapps**
1.  **PHP**: En el `Dockerfile`, usa la imagen oficial `php:fpm` (con **PHP-FPM**) y habilita **OPcache** con `opcache.enable=1` y `opcache.validate_timestamps=0` (esto último requiere reiniciar el proceso tras cada despliegue, algo que Kubernetes hace de forma natural con un `RollingUpdate`).
2.  **Go**: Un `Dockerfile` multi-etapa que compile el binario y lo copie a una imagen base mínima (ej. `scratch` o `alpine`).
3.  **Pipeline genérico**: `Build` → `Test` → `Docker Build & Push` → `Deploy con Kustomize`. Para Azure DevOps, puedes usar la tarea `KubernetesManifest@0` para aplicar tus manifiestos de Kustomize.

**Paso 2: Operadores de Kubernetes para bases de datos y colas**
La forma más "DevOps" de mantener MySQL, MongoDB, Redis y RabbitMQ en el clúster es usar **Operadores**, que automatizan el ciclo de vida (aprovisionamiento, escalado, backups, failover).
- **KubeBlocks**: Un operador "todo en uno" que gestiona **MySQL, MongoDB, Redis, RabbitMQ**, entre otros, con una API unificada.
- **RabbitMQ Cluster Operator**: Operador oficial para desplegar clústeres de RabbitMQ de alta disponibilidad.
- **Percona Operator for MongoDB**: Para despliegues de MongoDB con réplica sets o sharding.
- **Redis Operator**: Para Redis con Sentinel (alta disponibilidad).

**Paso 3: Observabilidad unificada con Grafana (Métricas, Logs y Trazas)**
La oferta exige observabilidad con Grafana. La pila open-source estándar es:
1.  **Prometheus**: Recoge **métricas** (CPU, latencia, QPS) de Kubernetes y las aplicaciones.
2.  **Loki**: Agrega **logs** de todos los pods, etiquetados con metadatos de Kubernetes.
3.  **Tempo**: Almacena **trazas** distribuidas para seguir una petición a través de microservicios (Go, PHP) y encontrar cuellos de botella.
4.  **Grafana**: Se conecta a las tres fuentes anteriores como **datasources** y permite crear dashboards unificados y alertas.

**Paso 4: Resolución de incidencias "del clúster al código"**
1.  **Inspección del clúster**: `kubectl describe pod <pod>` para ver eventos (ej. `OOMKilled`), `kubectl logs <pod>` para los logs de la aplicación.
2.  **Correlación con métricas y trazas**: Usa Grafana para ver si el fallo coincide con un pico de latencia (métrica) o una traza concreta que se detuvo en un servicio.
3.  **Código**: Una vez identificado el servicio, revisa el código (PHP con OPcache, Go) para la causa raíz (RCA).

**Paso 5: Mantenimiento continuo**
- **Backups**: Los operadores (KubeBlocks, Percona, etc.) permiten definir políticas de backup automáticas.
- **Actualizaciones**: Usa `kubectl rollout restart deployment/<nombre>` para forzar un reinicio controlado (útil para limpiar OPcache en PHP).
- **Monitorización de recursos**: Vigila el uso de disco/memoria de las bases de datos a través de Grafana para anticipar escalados.

---

### 📋 Resumen de herramientas clave por área

| Área | Herramientas / Conceptos clave |
| :--- | :--- |
| **Orquestación** | Kubernetes (AKS, GKE), `kubectl`, Kustomize (`base`/`overlays`) |
| **CI/CD** | GitHub Actions, Azure DevOps, Cloud Build, Dockerfile multi-etapa |
| **Backend** | PHP-FPM, OPcache, Go (compilación), pruebas unitarias |
| **Datos y Colas** | Operadores (KubeBlocks, RabbitMQ Cluster Operator, Percona para MongoDB), servicios gestionados (Azure Database, Cloud SQL) |
| **Observabilidad** | Grafana + Prometheus (métricas) + Loki (logs) + Tempo (trazas) |
| **Diagnóstico** | `kubectl describe/logs`, análisis de causas raíz (RCA) |

Si sigues estas guías, cubrirás todos los frentes técnicos que exige la oferta de Happydonia.
