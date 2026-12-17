# Plataforma de simuladores

Unifica los cuatro proyectos (`simuladorAzure`, `simuladorGoogleCloude`, `simuladorCommandsPods` y
`testsEntornoServicioNube`) en una sola aplicación web con **login común**, **menú lateral** para elegir el área de
trabajo y **una sola base de datos SQLite** (`data/simuladores.db`). Los proyectos originales no se han modificado.

Cada usuario tiene su propio mundo en cada área: lo que crea, edita o borra queda guardado con su id y no lo ven los
demás. La pantalla **Inicio** resume lo que ha hecho el usuario en cada área y muestra su actividad reciente.

## Requisitos
- Node.js 20 o superior (probado con 24).
- Python 3.10 o superior con PyYAML (`pip install -r modules/commands/requirements.txt`), para el área de Comandos.

## Uso
```bash
npm install
npm run dev          # http://localhost:3000  (Azure se compila al vuelo la primera vez)
# producción
npm run build        # compila el módulo Azure (Next.js)
npm start
```
Variables: `PORT` (3000), `SIM_DB` (ruta de la base de datos), `PYTHON` (ejecutable de Python), `AUTH_SECRET`
(firma de la cookie; si no se define se genera y se guarda en la base de datos).

Restablecer datos (con el servidor parado): `node scripts/reset-db.mjs --user <usuario>` (mundo de un usuario en todas
las áreas) o `node scripts/reset-db.mjs --all` (todo, incluidas las cuentas). Cada área tiene además su propio
"restablecer" que sólo afecta al usuario actual.

## Áreas
| Menú | Ruta | Origen | Cómo guarda los datos |
|---|---|---|---|
| Inicio | `/#/inicio` | nuevo | Resumen y actividad de todas las áreas (`/api/me/summary`) |
| Azure | `/azure` | simuladorAzure (Next.js) | tablas `az_*` con `tenant_id`: cada usuario tiene su tenant, sembrado al entrar la primera vez; el usuario es `usr-me`, Global Administrator, `<usuario>@contoso.onmicrosoft.com` |
| Google Cloud | `/gcp/` + `/api/gcp/*` | simuladorGoogleCloude | tablas `gcp_*` con `user_id` |
| AWS | `/aws/` + `/api/aws/*` | nuevo | tablas `aws_accounts`, `aws_resources`, `aws_activity` (CloudTrail) y `aws_settings` con `user_id`; al entrar se siembra la cuenta `123456789012` (más una cuenta *sandbox* de Organizations) con VPC por defecto en las 20 regiones y Apigee Hybrid sobre EKS en 8 regiones |
| Comandos | `/terminal` + `/api/cmd/*` | simuladorCommandsPods (Python) | tablas `cmd_*` con `user_id`; el rol (sre/developer/viewer) se elige al registrarse o en *Mi perfil* |
| Tests | `/tests/` + `/api/tests/*` | testsEntornoServicioNube | `test_state` (sesiones en curso) y `test_attempts` (un registro por test terminado) |
| Glosario | `/#/glosario` | nuevo | Sin datos: `public/assets/glossary-data.js` (términos, siglas en inglés y español, explicación, ejemplo y relacionados) |
| Azure desplegado | `/azure` (mundo `tienda`) | simuladorAzure | tablas `az_*` del usuario sombra (ver abajo); sembrado con `modules/azure/lib/seed-tienda.js` |
| Google Cloud desplegado | `/gcpd/` + `/api/gcpd/*` | simuladorGoogleCloude | tablas `gcp_*` del usuario sombra; sembrado con `seedTienda()` de `modules/gcp/api.mjs` |
| Multicloud + comandos | `/#/multicloud` | nuevo | Terminal (`/terminal?mc=1`) junto a los dos portales desplegados |

### AWS
Consola de AWS simulada (`modules/aws`): barra superior con buscador de servicios, selector de región (20 regiones; los servicios
globales como IAM, S3, Route 53 u Organizations muestran *Global*) y de cuenta (Organizations), favoritos, *Recently visited*,
migas de pan, tablas con filtro/orden/selección y formularios con coste mensual estimado y el comando equivalente de la AWS CLI.
42 servicios y 98 tipos de recurso: EC2, Auto Scaling, Lambda, EKS (clústeres, grupos de nodos, complementos, *access entries*,
Pod Identity, Fargate, actualizaciones de versión una a una con *upgrade insights*), ECR, S3, Backup, RDS/Aurora, ElastiCache,
DocumentDB, VPC (subredes, tablas de rutas, IGW, NAT, SG, NACL, EIP, endpoints, peering, Transit Gateway, VPN, Flow Logs),
ELB, Route 53, CloudFront, API Gateway (autorizadores JWT), Direct Connect, IAM (usuarios, grupos, roles con política de confianza
generada, IRSA con proveedores OIDC, políticas JSON validadas), Cognito, ACM, KMS, Secrets Manager, WAF, Shield, GuardDuty,
Security Hub, SQS, SNS, EventBridge, Step Functions, Amazon MQ, MSK, OpenSearch, CloudWatch (alarmas, paneles, logs, Synthetics,
métricas, Logs Insights), Managed Grafana/Prometheus, CloudTrail (historial de eventos real de lo que haces), CloudFormation,
Systems Manager, Organizations (SCP), CodeBuild, CodePipeline, Budgets, Cost Explorer (con previsión de capacidad) y Pricing Calculator.
**CloudShell** (icono de terminal) ejecuta `aws` (`--output json|table|text|yaml`, `--query` JMESPath básico), `eksctl` y `kubectl`
(tras `aws eks update-kubeconfig`) sobre los mismos datos que la consola.

### Empresa desplegada ("Tienda")
La empresa de la oferta ya montada: `aks-dev/pre/prod` en `rg-tienda-*` (suscripción `tienda-sub-001`), ACR `tiendaregistry`,
Key Vault, redes, alertas y presupuestos en Azure; proyectos `tienda-dev/pre/prod` con `gke-*`, microservicios Go, RabbitMQ y MongoDB
en Google Cloud. Son los mismos nombres que usa el terminal de Comandos.

- **Usuario sombra**: cada usuario tiene un segundo usuario `~tienda~<id>` (no puede iniciar sesión) cuyo id es el tenant de Azure y el
  `user_id` de GCP del mundo desplegado (`core/worlds.mjs`). Así el mundo base y el desplegado no se mezclan.
- **Un solo `/azure`**: la app Next.js tiene un único basePath; la preferencia `azWorld` (`base` | `tienda`) decide qué mundo sirve.
  La plataforma la fija (`PUT /api/me/prefs {azWorld}`) antes de mostrar un área de Azure y recarga el iframe si el mundo cambió.
- **Sincronización con el terminal** (`modules/commands/simulador/portal_sync.py`): antes de cada comando se traen al terminal los cambios
  hechos en los portales (nodos, versión y encendido de AKS/GKE, réplicas de cargas de GKE) y después se llevan a los portales los del
  terminal (también namespaces y pods de AKS, y Deployments/StatefulSets de GKE). Si ambos cambian lo mismo, gana el terminal.
  `POST /api/cmd/sync` sincroniza sin ejecutar nada. El terminal avisa a la plataforma con `postMessage({type:'sim-cmd-done'})`.
- `node scripts/reset-db.mjs --user ana` borra también el mundo desplegado de `ana`.

## Tema claro / oscuro
En el menú lateral, **Tema** cambia entre Claro → Oscuro → Según el sistema; en *Mi perfil → Apariencia* se elige con
vista previa y se decide si se aplica también en Azure, Google Cloud, AWS y Tests (activado por defecto; el terminal siempre es
oscuro). Se guarda en la cuenta (`user_prefs`: `theme` y `themeSync`) y, para pintar sin parpadeo, también en el
navegador (`localStorage`). Con la sincronización activa el servidor actualiza `gcp_settings.dark`, `aws_settings.dark` y
`test_state.ajustes.tema`, la plataforma pone la cookie `theme` de Azure, y las áreas ya abiertas cambian al momento
mediante `postMessage({ type: 'sim-theme', theme })`.

## Arquitectura
```
server.mjs                 servidor HTTP único: login, menú, APIs, estáticos y Next.js (Azure) en /azure
core/db.mjs                conexión a la base de datos única y tablas comunes (users, user_prefs, test_*)
core/auth.mjs              registro, login (scrypt), cookie de sesión firmada, perfil
public/                    login.html, app.html (menú lateral + área de trabajo), terminal.html
modules/azure/             app Next.js (basePath /azure); recibe el usuario en cabeceras x-sim-* que pone el servidor
modules/gcp/api.mjs        API de Google Cloud (antes server.js) limitada al usuario; public/ es la consola
modules/aws/api.mjs        API de AWS (cuentas × regiones, validaciones, acciones, CloudTrail, costes); public/ es la consola
                           (registry.js: 42 servicios y 98 tipos de recurso; cli.js: AWS CLI, eksctl y kubectl de CloudShell)
modules/commands/bridge.py proceso Python persistente: ejecuta comandos por usuario y devuelve la salida (JSON por línea)
modules/tests/             app de tests; guarda el progreso en el servidor (localStorage sólo si se abre como fichero)
```
Cada área se muestra en un iframe dentro del área de trabajo; al cambiar de área el iframe anterior se conserva, así no
se pierde lo que estabas haciendo. La autenticación la hace siempre `server.mjs`: los módulos nunca ven peticiones sin
sesión, y las cabeceras `x-sim-*` que envíe el cliente se descartan.
