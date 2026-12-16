
  El simulador está terminado y lo he probado de punta a punta con scripts. Resolví los 13 incidentes con comandos reales,
  completé las 18 tareas y probé dos usuarios con roles distintos. Un barrido de todos los comandos (sin argumentos, con --help
  y con argumentos falsos) terminó sin errores internos ni bloqueos. Las pruebas corrieron sobre bases de datos temporales;
  data/simulador.db se creará la primera vez que lo arranques.

  Cómo usarlo

  pip install -r requirements.txt
  python sim.py                                # menú de login / registro
  python sim.py --register ana --role sre      # roles: sre | developer | viewer
  python sim.py --user ana -c "kubectl get pods -A"
  python sim.py --user ana --script ejercicios.sh --echo
  Dentro del simulador, empieza por help, cat ~/README.txt e incident list. El progreso se ve con progress.

  Qué incluye

  - Incidentes: 13, del INC-001 al INC-013, con pistas y puntuación sobre 100.
    - incident start mete el fallo en tu propio mundo (OOMKilled, ImagePullBackOff, Redis sin memoria con noeviction, MySQL con
      demasiadas conexiones, DiskPressure, kubelet caído por la swap, drift de Kustomize, pipeline roto, etc.).
    - incident resolve comprueba que el servicio funciona de verdad y puntúa tu análisis de causa raíz con --rca.
  - Tareas: 18, con validación automática (tasks check).
  - Quiz: 30 preguntas tipo entrevista; los resultados se guardan en la base de datos (quiz stats).
  - CI/CD: un git push a main ejecuta el workflow del repo. Los tests de PHP y Go se evalúan sobre el código real: si rompes
    una función, el pipeline falla.
  - Usuarios y persistencia: cada usuario tiene su propio mundo. Al volver, siguen ahí tus pods, el contexto, el directorio
    actual y los port-forward abiertos. Un developer no puede escribir en prod.

  Errores encontrados y corregidos al probar

  - Los tests de Go pasaban aunque el código tuviera el bug, porque main.go no se podía traducir. Ahora se traduce función a
    función.
  - Los tests de PHP no se evaluaban porque el constructor __construct no se traducía bien.
  - Las opciones de kubectl delante del subcomando (kubectl -n X set ...) no funcionaban.
  - kubectl describe pod daba un error interno.
  - Ni git checkout -- . ni git restore . funcionaban.
  - Las consultas MySQL con bd.tabla fallaban, y db.getSiblingDB() no estaba soportado en mongosh.
  - Faltaban rabbitmqadmin declare exchange y declare binding.
  - sudo dejaba los permisos de root activos para los comandos siguientes.
  - mysql, redis y mongo se colgaban sin terminal. Además, cualquier error interno ya no cierra la sesión.
  - Ahora rollout undo funciona en los incidentes inyectados.

  Hay comportamientos que parecen fallos pero son deliberados, como en un entorno real:
  - ssh a un nodo: pide antes una clave creada con ssh-keygen.
  - gcloud: exige gcloud config set project.
  - rabbitmqadmin: si queda abierto un port-forward a otro clúster, falla la autenticación porque cada clúster tiene su propio
    secret. Ahora muestra una pista.

  He añadido requirements.txt y un README.md en español.
