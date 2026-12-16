# Simulador DevOps/SRE en línea de comandos

Practica desde la terminal el puesto: **operar AKS/GKE (dev, pre, prod) con Kustomize, mejorar CI/CD (PHP, Go, webapps),
mantener MySQL, MongoDB, Redis y RabbitMQ, observabilidad con Grafana/Prometheus/Loki y resolver incidencias de producción
desde el clúster hasta el código**.

Todo se guarda en SQLite (`data/simulador.db`): cada usuario tiene su propio mundo (6 clústeres, repos git, bases de datos,
registry, ficheros) y sus cambios siguen ahí al volver a entrar. Los comandos se validan como en la realidad (contexto,
credenciales, RBAC por rol, secretos, port-forward, tests que se ejecutan de verdad sobre el código, etc.).

## Instalación y uso

```bash
pip install -r requirements.txt
python sim.py                                  # menú: login / registro
python sim.py --register ana --role sre        # crear usuario (sre | developer | viewer)
python sim.py --user ana                       # entrar directamente
python sim.py --user ana -c "kubectl get pods -A"
python sim.py --user ana --script ejercicios.sh --echo
```

Variables: `SIMPODS_DB` (ruta de la base de datos), `SIMPODS_PASSWORD` (contraseña no interactiva), `SIMPODS_DEBUG=1` (trazas).

## Dentro del simulador

| Comando | Para qué |
|---|---|
| `help`, `help <área>`, `help <comando>` | Guía y comandos por área (≈250 comandos) |
| `cat ~/README.txt` | Descripción del entorno y repos |
| `incident list / start INC-00X / hint / check / resolve --rca "..."` | 13 incidentes de producción con puntuación |
| `tasks` / `tasks check` | 18 tareas prácticas con validación automática |
| `quiz [área] [-n N]` / `quiz stats` | Preguntas tipo entrevista |
| `progress` | Progreso: incidentes, tareas, quiz, cobertura de comandos |
| `reset-world --yes` | Restaura tu mundo (conserva el progreso) |

Roles: **sre** (todo), **developer** (prod de sólo lectura), **viewer** (sólo lectura).

## Entorno simulado

- Clústeres `aks-dev/pre/prod` (backend PHP, webapp, MySQL, Redis, Prometheus, Grafana, Loki, Alertmanager) y
  `gke-dev/pre/prod` (microservicios Go, RabbitMQ, MongoDB). Sólo los contextos de dev vienen configurados:
  el resto requiere `az aks get-credentials` / `gcloud container clusters get-credentials`.
- Repos en `~/repos`: `php-backend`, `go-orders`, `go-payments`, `webapp`, `platform-k8s` (base + overlays de Kustomize).
  Un `git push` a `main` ejecuta el workflow `.github/workflows/ci.yml` (tests → build/push → deploy a dev).
- Herramientas: kubectl, kustomize, helm, k9s, stern, docker/podman/crictl, git/gh, go, php/composer/phpunit/phpstan,
  npm/vite, mysql, mongosh, redis-cli, rabbitmqctl/rabbitmqadmin, promtool, amtool, logcli, jq/yq, az, gcloud,
  y comandos Linux (ssh a nodos, systemctl, journalctl, df/du, swapoff…), con pipes, redirecciones, `&&`, `$(...)` y heredocs.
