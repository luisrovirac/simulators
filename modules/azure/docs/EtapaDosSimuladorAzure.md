# Etapa 2 · Simulador de Azure

## Gobernanza
- **Bloqueos de recursos** (`/api/locks`, pestaña «Bloqueos» en recursos y grupos): `CanNotDelete` y `ReadOnly` heredados suscripción → grupo → recurso. Se aplican en crear/editar/borrar/acciones/mover; solo Owner, Global Admin y User Access Admin pueden gestionarlos (Contributor no).
- **Azure Policy** (`/policy`, `lib/governance.js`): 12 definiciones integradas con efectos Deny / Audit / Modify, asignables a tenant, suscripción o grupo. Deny devuelve `RequestDisallowedByPolicy`; Modify hereda etiquetas del grupo; informe de cumplimiento en vivo.

## Operaciones
- **Implementaciones ARM** (`/deployments`, `lib/arm.js`): parámetros, variables, `copy`/`copyIndex()`, `condition`, salidas, funciones comunes; What-If; modos Incremental y Complete; validación previa de bloqueos y directivas; plantillas de inicio rápido; exportación de la plantilla del grupo completo.
- **Mover recursos** entre grupos (portal y `az resource move`).
- **Resource Graph Explorer** (`/resource-graph`, `lib/kql.js`): subconjunto de KQL (where, project, extend, summarize … by, order, top, take, count, distinct).
- **Advisor y Defender for Cloud** (`/advisor`, `/defender`, `lib/advisor.js`): recomendaciones en los 5 pilares del WAF calculadas en vivo, «Corrección rápida» y puntuación segura por control.
- **Análisis de costos** (`/cost/analysis`, `/api/cost`): costo acumulado del mes, previsión, presupuesto y desglose por servicio, grupo, región, suscripción y etiqueta.

## Servicios
- 22 tipos nuevos (AKS, VMSS, discos, Function App, Container Apps, Logic Apps, Cosmos DB, PostgreSQL, Redis, Load Balancer, Application Gateway, Firewall, Bastion, VPN Gateway, Private Endpoint, DNS, Front Door, Recovery Services, Service Bus, Event Hubs, API Management, Data Factory).
- **Configuración del servicio** (subrecursos del plano de datos, `lib/catalog-ext.js`): contenedores de blobs, recursos compartidos de archivos y reglas de ciclo de vida, secretos/claves/certificados de Key Vault, reglas NSG con prioridades y comprobación del flujo de IP, subredes (CIDR validado, 5 IP reservadas), emparejamientos y UDR, firewall y bases de datos SQL, configuración de la app/ranuras de implementación, grupos de nodos de AKS, elementos de copia de seguridad, colas, API, etc.

## Cloud Shell
Nuevos comandos: `az lock`, `az policy`, `az deployment group list`, `az advisor recommendation list`, `az graph query`, `az aks|functionapp|cosmosdb|containerapp|redis|vmss list`, `az network vnet subnet`, `az network nsg rule`, `az keyvault secret`, `az storage container`, `az resource move`, `az backup vault list`.

## Entrevista
3 laboratorios nuevos (9–11: Policy + bloqueos, segmentación de red, BCDR + IaC) y 6 preguntas nuevas.

> Las bases de datos existentes reciben los datos nuevos automáticamente (migración `seeded_v2`); `npm run reset-db` deja todo como recién instalado.
