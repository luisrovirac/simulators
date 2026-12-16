
Las cuatro opciones nuevas ya están en el menú lateral y funcionan. Las probé con el servidor en marcha y en un navegador
  automático (Chromium), con una base de datos temporal, sin errores de JavaScript. Tu base de datos real no se tocó.

  1. Glosario: tiene 421 términos. Cada uno aparece como AKS (Azure Kubernetes Service – Servicio de Kubernetes de Azure) y
     debajo su explicación; muchos llevan además un ejemplo de comando o de uso y términos relacionados.
     - Se puede buscar sin importar tildes ni mayúsculas.
     - Se puede filtrar por 12 temas y ordenar de la A a la Z o por tema.
  2. Azure desplegado: es el mismo portal de Azure, pero con la empresa de la propuesta ya montada (en el sistema la llamo
     "Tienda", el mismo nombre que ya usaba el terminal de Comandos):
     - los clústeres aks-dev, aks-pre y aks-prod, cada uno en su grupo de recursos;
     - el registro de imágenes tiendaregistry;
     - Key Vault, redes, alertas, presupuestos, bloqueos y permisos del equipo.

     Tu Azure normal (la empresa de ejemplo "Contoso") sigue igual y no se mezcla con este.
  3. Google Cloud desplegado: los proyectos tienda-dev, tienda-pre y tienda-prod.
     - Cada uno tiene su clúster gke-*, los microservicios Go, RabbitMQ y MongoDB.
     - También tienen Artifact Registry, Secret Manager, Monitoring y la red.
  4. Multicloud + comandos: el terminal a la izquierda y, a la derecha, el portal de Azure o el de Google Cloud desplegados.
     Incluye un panel de "Comandos útiles" que los escribe en el terminal con un clic.
     - Los clústeres del terminal son los mismos que ves en los portales.
     - Por ejemplo, az aks scale, gcloud container clusters resize o kubectl scale se reflejan en el portal justo después del
       comando.
     - Al revés también: si detienes un clúster o cambias réplicas en el portal, el terminal lo ve en el siguiente comando.
     - Si los dos lados cambian lo mismo, prevalece el terminal.

  Durante las pruebas encontré y corregí dos fallos:
  - "Azure desplegado" abría el Azure normal. Al alternar entre Azure, Azure desplegado y Multicloud, cada área muestra ahora
    su propio entorno.
  - Cambios duplicados en el registro. Un cambio hecho en el portal se anotaba además como si viniera del terminal.

  Límites que debes conocer:
  - La sincronización entre terminal y portales solo cubre lo que importa del clúster:
    - nodos, versión y encendido/apagado de AKS y GKE;
    - réplicas de las aplicaciones de GKE;
    - namespaces y número de pods de AKS.

    El resto, como Key Vault, alertas o permisos, vive solo en el portal.
  - La opción --query del comando az simulado da error con algunas expresiones, por ejemplo --query powerState -o tsv. Ya
    ocurría antes de estos cambios y no lo toqué; con -o json funciona.

  Al reiniciar tus datos con node scripts/reset-db.mjs --user <usuario> también se borra la empresa desplegada de ese usuario.
  El README explica las nuevas áreas y cómo funciona la sincronización. Para verlo, arranca con npm run dev y entra en las
  nuevas opciones del menú.

  *********
  He hecho los cuatro cambios en los tests. El validador pasa sin errores y probé la app en Chrome headless: funcionan el clic
  en las tarjetas, el barajado y los atajos de teclado.

  1. La correcta ya no es la más larga. Reescribí las opciones de las 50 preguntas con alternativas del Test 1 (opción
  múltiple) y del Test 4 (casos prácticos). Ahora la correcta es la más larga solo en 2–3 de cada 25 preguntas, en todos los
  tests de esos dos formatos, y siempre por pocos caracteres. Las cuatro opciones tienen una longitud parecida.

  2. Alternativas más creíbles. Quité las opciones absurdas, como «borrar el clúster» o «notificar y esperar». En su lugar hay
  comandos y conceptos reales que no encajan en ese contexto (kubectl diff -k frente a kubectl apply -k, composer update frente
  a composer install), errores habituales y respuestas correctas de otras preguntas adaptadas a la actual. Cada explicación
  dice también por qué falla la alternativa más tentadora.

  3. La respuesta cambia de lugar. En cada intento las opciones se barajan y la posición de la correcta se reparte por igual
  entre A, B, C y D, sin tres seguidas en la misma letra. En una prueba de 25 preguntas salió 6 veces en A, 6 en B, 7 en C y 6
  en D. Las teclas 1–4 eligen la opción que ves en esa posición. Las sesiones que estaban a medias siguen funcionando.

  4. Cada test multiplicado por 3. Ahora hay 15 tests, de 1A a 5C, con 300 preguntas en total, y cada uno cubre los 25
  subtemas. Las versiones B y C preguntan cosas parecidas a la original desde otro ángulo (otro síntoma, otro comando, otra
  consecuencia) y no se repiten entre sí. En verdadero/falso hay unas 12–13 verdaderas por test; las verdaderas siguen siendo
  algo más largas de media (unos 12 caracteres). En emparejamiento, cada ronda agrupa términos que se confunden entre sí.

  5. Tarjetas clicables. En la pantalla de inicio, si una tarjeta tiene un solo botón («Empezar test» o «Repetir test»), el
  clic en cualquier parte de la tarjeta hace lo mismo que el botón. También funciona con Enter o espacio. Las tarjetas con un
  test a medias tienen dos botones («Continuar» y «Reiniciar»), así que esas mantienen sus botones por separado.

  Otros cambios:
  - Nombres: los tests originales ahora se llaman «Test 1A»…«Test 5A».
  - Resumen de Inicio: en server.mjs, la actividad de la plataforma muestra los nombres de las 15 versiones.
  - Validador: creé modules/tests/scripts/validar-cobertura.mjs, que el README citaba pero no existía. Además de la cobertura,
    avisa si la correcta es la más larga en más del 40 % de las preguntas. Se ejecuta con node scripts/validar-cobertura.mjs.
  - README: actualizado con todo lo anterior.

  Pendiente de revisar:
  - Contenido nuevo: son unas 250 preguntas nuevas o reescritas; las comprobaciones automáticas pasan, pero conviene que
    alguien con conocimiento técnico repase el contenido.
  - Detalles en Test 3A y Test 5A: hay errores que no toqué. En el 3A, dos definiciones repiten la palabra de su propio término
    («Plano de control» → «control», «Binding» → «binding»), lo que da una pista. En el 5A, algunas palabras clave no aparecen
    en su propia respuesta modelo (t5q05, t5q07, t5q20).

*****
He creado docs/comandosBasicos.md. Cada comando va en su propio bloque con la explicación debajo, y en los ejemplos uso los
  nombres del entorno «Tienda» de la plataforma: aks-prod, gke-dev, rg-tienda-*, registry.tienda.io y los namespaces backend,
  web, microservices, data y monitoring.

  Tiene 21 secciones:

  - Antes de tocar nada: comprobar el contexto activo y ensayar los cambios antes de aplicarlos (kubectl diff,
    --dry-run=server, what-if).
  - Creación: acceso a Azure y GCP, y creación de infraestructura (grupos de recursos, red, registro de imágenes, AKS/GKE, Key
    Vault, Cloud SQL, Redis, Pub/Sub), namespaces y secretos.
  - Edición y despliegue: kubectl apply, set image, scale, rollout undo/restart, drain, Kustomize (build, edit set image),
    Helm, Docker y los registros de imágenes, Git y gh, y el build y CI/CD de PHP, Go y webapps (GitHub Actions, Azure
    Pipelines, Cloud Build).
  - Observabilidad: logs (kubectl logs --previous, stern, logcli), consultas PromQL típicas, promtool, silencios de alertas con
    amtool, la API de Grafana, KQL en Azure Monitor y Cloud Logging.
  - Incidencias: una secuencia paso a paso desde el clúster hasta el código, con una tabla de síntomas (CrashLoopBackOff,
    OOMKilled, ImagePullBackOff, Pending…), su causa probable y el siguiente paso.
  - Datos y colas: MySQL, MongoDB, Redis y RabbitMQ (diagnóstico, backups y la cola de mensajes muertos) y las bases de datos
    gestionadas.
  - Mantenimiento y operación: Linux en los nodos, red y certificados TLS, secretos y permisos (RBAC, IAM, bloqueos),
    actualización de AKS/GKE, escalado, backups, costes y limpieza, más jq, yq, grep, awk y sed.
  - Día a día: una rutina para el inicio del día, antes y después de desplegar, y al cerrar.
  - Comandos del simulador: incident, tasks, quiz y progress. Revisé en el código que quiz kubernetes -n 10 funciona.

  Algunos comandos son de uso real pero el simulador no los tiene, por ejemplo trivy, act y parte de az pipelines. Lo aviso al
  final del documento y remito a las guías 06 y 07, cuyos comandos sí se probaron en el simulador. Los comandos de esta chuleta
  no los he ejecutado.

  ********
He creado la guía en docs/despliegue.md. Va paso a paso y empieza por las tecnologías y la base de datos.

  Qué recoge:
  - Tecnologías: el servidor es Node.js 20 o superior sin framework. El módulo Azure usa Next.js 15.5 con React 19. El
    terminal está en Python 3 con PyYAML. El resto de páginas son HTML/JS sin framework. El login funciona con una
    cookie firmada.
  - Base de datos: solo hay una, SQLite, en un único fichero (data/simuladores.db, que se puede cambiar con SIM_DB).
    Cada módulo tiene sus tablas con un prefijo (az_*, gcp_*, cmd_*, test_*). No hay que instalar ningún servidor de
    base de datos: el MongoDB y el RabbitMQ que aparecen son simulados.

  Cómo queda montado, y por qué:
  El código pide los datos con rutas relativas (/api/...) y usa una cookie SameSite=Lax. Además, las páginas se
  comunican entre sí con postMessage y comprueban que vengan del mismo dominio. Si el frontend llamara directamente al
  backend en otro dominio, el login no funcionaría. Por eso, en la guía Netlify sirve las páginas y reenvía /api/*,
  /azure/* y /gcpd/* a tu servidor. Así todo funciona sin cambiar código. El módulo Azure tiene que quedarse en el
  backend porque es Next.js que genera las páginas en el servidor y lee la base de datos; Netlify solo lo reenvía.

  Pasos de la guía:
  - Parte A (servidor Linux): instalar Node 22, Python con PyYAML y sqlite3; ejecutar npm ci y npm run build; crear
    /etc/simuladores.env con AUTH_SECRET; dejarlo como servicio de systemd; y publicarlo con HTTPS. Para esto último
    hay dos opciones: Cloudflare Tunnel (recomendada, sin abrir puertos) o DuckDNS + Caddy abriendo puertos en el
    router.
  - Parte B (Netlify): el contenido completo del netlify.toml (cómo se genera la carpeta dist/ y las reglas que
    reenvían al backend), cómo crear el sitio desde GitHub y qué comprobar al final.
  - Parte C: copias de seguridad diarias de SQLite, cómo actualizar, cómo restablecer datos y una tabla de problemas
    frecuentes.

  Antes de seguirla:
  - El netlify.toml solo está escrito dentro de la guía; no he creado el archivo. Tendrás que copiarlo y cambiar
    https://api.TU-DOMINIO.com por la URL real de tu backend.
  - No he probado el despliegue. En concreto, no he comprobado en Netlify la variable NETLIFY_NEXT_PLUGIN_SKIP, que
    evita que Netlify intente desplegar Next.js por su cuenta. El límite de unos 26–30 s que Netlify pone a las
    peticiones reenviadas también lo cito de memoria.
  - Por ese límite, un comando largo del terminal podría cortarse si pasa por Netlify. La guía explica que en ese caso
    puedes entrar directamente por la URL del backend.
          