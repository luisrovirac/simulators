
Aquí tienes un desglose completo de todo lo que la oferta menciona, con la traducción de las siglas y una explicación breve de cada concepto. Lo he organizado por bloques para que puedas estudiar por áreas.

---

### 🧩 Bloques principales de la oferta

#### 1. Clústeres de Kubernetes gestionados: AKS y GKE

*   **AKS (Azure Kubernetes Service / Servicio de Kubernetes de Azure):** Servicio gestionado de Kubernetes que ofrece Microsoft Azure. Azure se encarga del plano de control (la “inteligencia” que orquesta los contenedores) y tú solo gestionas los nodos donde se ejecutan las aplicaciones.
*   **GKE (Google Kubernetes Engine / Motor de Kubernetes de Google):** Servicio equivalente de Google Cloud. Gestiona la infraestructura subyacente (redes, escalado, seguridad) para que puedas desplegar aplicaciones contenedorizadas sin preocuparte por la administración del clúster.
*   **Kubernetes (K8s):** Plataforma de orquestación de contenedores. Es el “sistema operativo” del clúster: decide dónde ejecutar cada contenedor, los reinicia si fallan, gestiona la red y el almacenamiento.
*   **Clúster:** Conjunto de máquinas (nodos) gestionadas por Kubernetes.
*   **Desarrollo, preproducción y producción:** Entornos con distintos niveles de criticidad. Producción es el que atiende a usuarios reales; preproducción es un espejo para probar cambios de forma segura; desarrollo es el entorno de trabajo diario.

#### 2. Gestión de configuración con Kustomize

*   **Kustomize:** Herramienta nativa de Kubernetes que permite personalizar los manifiestos YAML (los archivos que describen los recursos) para cada entorno sin usar plantillas complejas. Se integra en `kubectl` con el comando `kubectl apply -k`.
*   **Manifiesto YAML:** Archivo de texto que declara el estado deseado de un recurso de Kubernetes (un despliegue, un servicio, una configuración, etc.).
*   **Overlay / Base:** En Kustomize, la “base” contiene la configuración común y los “overlays” aplican parches específicos para cada entorno (p. ej., cambiar réplicas, imágenes o variables de entorno entre desarrollo y producción).

#### 3. Pipelines de CI/CD para PHP, Go y webapps

*   **CI/CD (Continuous Integration / Continuous Delivery / Continuous Deployment):** Conjunto de prácticas y herramientas que automatizan el ciclo de vida del software. La Integración Continua (CI) fusiona y prueba el código de forma automatizada; la Entrega/Despliegue Continuo (CD) lo empaqueta y lo lleva a los entornos de forma fiable.
*   **Pipeline (canalización):** Secuencia automatizada de pasos (compilar, testear, construir imagen, desplegar, etc.) que se ejecuta con cada cambio en el código.
*   **PHP (PHP: Hypertext Preprocessor):** Lenguaje de programación del lado del servidor, muy usado en el backend de aplicaciones web. En un pipeline de CI/CD se suelen automatizar tareas como `composer install`, análisis estático, tests con PHPUnit y construcción de imágenes Docker.
*   **Go (Golang):** Lenguaje de programación compilado, eficiente y muy usado para microservicios. En CI/CD se compila el binario, se ejecutan tests y se construye la imagen del contenedor.
*   **Microservicios:** Arquitectura en la que una aplicación se divide en servicios pequeños e independientes que se comunican entre sí (por HTTP, mensajería, etc.).
*   **Webapps (aplicaciones web):** Aplicaciones a las que se accede mediante un navegador. El pipeline debe cubrir su build, tests y despliegue.

#### 4. Mantenimiento de bases de datos y colas de mensajes

*   **MySQL:** Sistema de gestión de bases de datos relacional (SQL). Ideal para aplicaciones web con muchas lecturas y consultas complejas; es el estándar en ecosistemas como WordPress o Laravel.
*   **MongoDB:** Base de datos NoSQL orientada a documentos (JSON/BSON). Útil cuando el esquema de datos es flexible o cambia con rapidez.
*   **Redis:** Almacén de datos en memoria (clave-valor). Se usa para caché, gestión de sesiones y operaciones en tiempo real. Aunque es en memoria, puede persistir datos en disco de forma periódica.
*   **RabbitMQ:** Broker de mensajes (message broker) basado en el protocolo AMQP. Permite desacoplar servicios mediante colas de tareas, enrutamiento de mensajes y patrones de publicación/suscripción. Se usa para comunicación asíncrona y tolerancia a fallos.
*   **Mantenimiento de estos sistemas:** Implica monitorizar su salud (conexiones, uso de disco, memoria), gestionar copias de seguridad, aplicar parches de seguridad, revisar la replicación y el failover (conmutación por error), y asegurar que los recursos no se agoten.

#### 5. Observabilidad con Grafana

*   **Grafana:** Plataforma de visualización y observabilidad. Se conecta a fuentes de datos como Prometheus (métricas), Loki (logs) o Tempo (trazas) para crear dashboards interactivos y configurar alertas.
*   **Observabilidad:** Capacidad de entender el estado interno de un sistema a partir de sus señales externas. Los tres pilares clásicos son:
    *   **Métricas:** Valores numéricos en el tiempo (CPU, latencia, QPS). Son la base de las alertas.
    *   **Logs (registros):** Eventos textuales que dejan un rastro de auditoría y contexto sobre lo que ocurrió en un proceso o servicio.
    *   **Trazas (traces):** Seguimiento de una petición a través de todos los servicios que participan en su procesamiento, lo que permite identificar cuellos de botella en arquitecturas de microservicios.

#### 6. Resolución de incidencias de producción (del clúster al código)

*   **Incidente de producción:** Cualquier evento que degrada o interrumpe un servicio en el entorno real. El objetivo es restaurar el servicio cuanto antes y, después, encontrar la causa raíz.
*   **Diagnóstico desde el clúster hasta el código:** Enfoque que combina la inspección de la infraestructura (estado de los pods, nodos, eventos de Kubernetes) con la revisión de la aplicación (logs, trazas, métricas de negocio) para localizar el origen del fallo. Herramientas como `kubectl describe`, `kubectl logs` o el análisis de códigos de salida (p. ej., `OOMKilled` con exit code 137) son fundamentales.
*   **Causa raíz (Root Cause Analysis, RCA):** Proceso de investigar no solo el síntoma, sino la razón última por la que se produjo el incidente, para evitar que se repita.

---

### 📝 Resumen de siglas y conceptos clave

| Sigla / Término | Significado | Explicación breve |
| :--- | :--- | :--- |
| **AKS** | Azure Kubernetes Service | Kubernetes gestionado por Microsoft Azure. |
| **GKE** | Google Kubernetes Engine | Kubernetes gestionado por Google Cloud. |
| **CI/CD** | Continuous Integration / Continuous Delivery | Automatización de la integración, pruebas y despliegue de software. |
| **PHP** | PHP: Hypertext Preprocessor | Lenguaje de programación para backend web. |
| **Go** | Go (Golang) | Lenguaje compilado para microservicios y herramientas. |
| **Webapps** | Aplicaciones web | Software al que se accede vía navegador. |
| **MySQL** | — | Base de datos relacional (SQL). |
| **MongoDB** | — | Base de datos NoSQL orientada a documentos. |
| **Redis** | — | Almacén clave-valor en memoria (caché, sesiones). |
| **RabbitMQ** | — | Broker de mensajes para comunicación asíncrona. |
| **Grafana** | — | Plataforma de visualización y observabilidad. |
| **Observabilidad** | — | Métricas, logs y trazas para entender el sistema. |
| **RCA** | Root Cause Analysis | Análisis de causa raíz de un incidente. |

La oferta combina **operaciones de infraestructura (Kubernetes, Kustomize)**, **ingeniería de plataforma (CI/CD, observabilidad)** y **resolución de problemas de extremo a extremo (desde el clúster hasta el código)**. Si dominas estos bloques, tendrás una base muy sólida para la posición.

*************************
Diccionario
He recorrido el texto en el orden en que aparecen los términos técnicos por primera vez. Incluyo también términos que estaban dentro de otras definiciones (por ejemplo, **AMQP**, **plano de control**, **pods**, **OOMKilled**). Cuando un término ya definido reaparece, no lo repito.

---

## 1. Clústeres de Kubernetes gestionados: AKS y GKE

1. **Clúster** — Conjunto de máquinas o nodos gestionados por Kubernetes para ejecutar aplicaciones contenedorizadas.
2. **Kubernetes (K8s)** — Plataforma de orquestación de contenedores. “K8s” es una abreviatura: K + 8 letras intermedias + s. Decide dónde ejecutar contenedores, los reinicia si fallan y gestiona red y almacenamiento.
3. **Servicio gestionado** — Servicio cloud en el que el proveedor administra parte de la infraestructura; tú te centras en la aplicación.
4. **AKS (Azure Kubernetes Service / Servicio de Kubernetes de Azure)** — Kubernetes gestionado por Microsoft Azure. Azure administra el plano de control y tú gestionas los nodos donde corren las aplicaciones.
5. **GKE (Google Kubernetes Engine / Motor de Kubernetes de Google)** — Kubernetes gestionado por Google Cloud. Gestiona infraestructura subyacente como redes, escalado y seguridad.
6. **Azure / Microsoft Azure** — Nube pública de Microsoft donde se ejecuta AKS.
7. **Plano de control** — Conjunto de componentes que gestionan el estado del clúster y reciben las instrucciones de Kubernetes. En AKS/GKE lo administra el proveedor.
8. **Nodos** — Máquinas físicas o virtuales que forman el clúster y ejecutan los contenedores.
9. **Contenedores / aplicaciones contenedorizadas** — Unidades ligeras que empaquetan una aplicación y sus dependencias para ejecutarse de forma aislada.
10. **Google Cloud** — Nube pública de Google donde se ejecuta GKE.
11. **Infraestructura subyacente** — Recursos base del cloud: redes, escalado, seguridad, máquinas, almacenamiento, etc.
12. **Redes** — Configuración de conectividad entre nodos, servicios y aplicaciones dentro y fuera del clúster.
13. **Escalado** — Capacidad de aumentar o reducir recursos o réplicas según la demanda.
14. **Seguridad** — Controles de acceso, aislamiento, cifrado, permisos y políticas del clúster.
15. **Orquestación de contenedores** — Automatización de despliegue, escalado, red, reinicio y gestión de contenedores.
16. **Sistema operativo del clúster (analogía)** — Comparación didáctica: Kubernetes no es un sistema operativo real, pero coordina recursos como si lo fuera.
17. **Reinicio automático / auto-reparación** — Kubernetes reinicia contenedores o reemplaza instancias que fallan.
18. **Almacenamiento** — Recursos persistentes o efímeros que usan las aplicaciones dentro del clúster.
19. **Entornos: desarrollo, preproducción y producción** — Desarrollo es el entorno diario; preproducción es un espejo seguro para probar; producción atiende a usuarios reales y es el más crítico.

---

## 2. Gestión de configuración con Kustomize

20. **Kustomize** — Herramienta nativa de Kubernetes para personalizar manifiestos YAML por entorno sin plantillas complejas.
21. **Manifiestos YAML** — Archivos de texto que declaran el estado deseado de recursos Kubernetes. **YAML** = *YAML Ain’t Markup Language* / “YAML no es un lenguaje de marcado”.
22. **kubectl** — CLI oficial de Kubernetes. **CLI** = *Command Line Interface* / Interfaz de Línea de Comandos.
23. **kubectl apply -k** — Comando que aplica una configuración de Kustomize.
24. **Plantillas complejas** — Sistemas de plantillas con lógica que Kustomize evita al usar bases y parches.
25. **Base** — Configuración común de Kustomize que sirve de punto de partida.
26. **Overlay** — Capa de Kustomize que aplica cambios específicos sobre una base para un entorno concreto.
27. **Parches** — Modificaciones puntuales sobre la configuración base: réplicas, imágenes, variables, etc.
28. **Réplicas** — Número de copias de un pod o servicio ejecutándose.
29. **Imágenes** — Plantillas empaquetadas de software, normalmente imágenes de contenedor.
30. **Variables de entorno** — Valores de configuración inyectados en los contenedores, como URLs, credenciales o modos de ejecución.

---

## 3. Pipelines de CI/CD para PHP, Go y webapps

31. **CI/CD** — *Continuous Integration / Continuous Delivery / Continuous Deployment* / Integración Continua / Entrega Continua / Despliegue Continuo. Prácticas que automatizan integración, pruebas, empaquetado y despliegue.
32. **Integración Continua (CI)** — Fusión y prueba automatizada del código con cada cambio.
33. **Entrega Continua (Continuous Delivery)** — El software se empaqueta y queda listo para desplegar de forma fiable, normalmente con aprobación manual.
34. **Despliegue Continuo (Continuous Deployment)** — Cada cambio validado se despliega automáticamente en producción.
35. **Pipeline / canalización** — Secuencia automatizada de pasos: compilar, testear, construir imagen, desplegar, etc.
36. **Compilar, testear, construir imagen y desplegar** — Pasos típicos de un pipeline: generar el artefacto, ejecutar pruebas, crear la imagen de contenedor y publicarla en un entorno.
37. **PHP (PHP: Hypertext Preprocessor)** — Lenguaje de programación del lado del servidor muy usado en backend web.
38. **Backend** — Parte servidor de una aplicación: lógica de negocio, APIs, acceso a datos, etc.
39. **Composer / composer install** — Composer es el gestor de dependencias de PHP; `composer install` instala las dependencias definidas en el proyecto.
40. **Análisis estático** — Revisión automática del código sin ejecutarlo para detectar errores, malas prácticas o problemas de seguridad.
41. **PHPUnit** — Framework de pruebas automatizadas para PHP.
42. **Docker** — Plataforma para construir y ejecutar contenedores.
43. **Imagen Docker** — Plantilla inmutable que contiene una aplicación y sus dependencias para ejecutarse en un contenedor.
44. **Go (Golang)** — Lenguaje de programación compilado, eficiente y habitual en microservicios.
45. **Lenguaje compilado / binario** — Go genera un ejecutable binario a partir del código fuente; el pipeline lo compila, prueba y empaqueta.
46. **Microservicios** — Arquitectura que divide una aplicación en servicios pequeños e independientes.
47. **HTTP (Hypertext Transfer Protocol / Protocolo de Transferencia de Hipertexto)** — Protocolo de comunicación usado por servicios web y APIs.
48. **Mensajería** — Comunicación entre servicios mediante mensajes o colas, no necesariamente directa.
49. **Webapps / aplicaciones web** — Aplicaciones accesibles desde el navegador; su pipeline cubre build, tests y despliegue.
50. **Build** — Proceso de construir o empaquetar la aplicación.
51. **Tests** — Pruebas automatizadas que validan el comportamiento del software.

---

## 4. Bases de datos y colas de mensajes

52. **MySQL** — Sistema de gestión de bases de datos relacional muy usado en aplicaciones web.
53. **SGBD (Sistema Gestor de Bases de Datos)** — Software que permite crear, consultar, modificar y administrar bases de datos.
54. **SQL (Structured Query Language / Lenguaje de Consulta Estructurado)** — Lenguaje estándar para consultar y manipular bases de datos relacionales.
55. **Base de datos relacional** — Organiza datos en tablas con filas, columnas y relaciones.
56. **MongoDB** — Base de datos NoSQL orientada a documentos.
57. **NoSQL (Not Only SQL / No solo SQL)** — Familia de bases de datos que no siguen el modelo relacional clásico.
58. **Documentos JSON/BSON** — **JSON** = *JavaScript Object Notation* / Notación de Objetos JavaScript. **BSON** = *Binary JSON* / JSON Binario. Formatos de datos usados por MongoDB.
59. **Esquema** — Estructura que define cómo se organizan los datos; en MongoDB suele ser flexible.
60. **Redis** — Almacén de datos en memoria de tipo clave-valor.
61. **Clave-valor** — Modelo de datos donde cada valor se guarda asociado a una clave única.
62. **En memoria** — Los datos viven principalmente en RAM, lo que da muy baja latencia.
63. **Caché** — Almacenamiento temporal de datos para acelerar accesos repetidos.
64. **Sesiones** — Datos asociados a la interacción de un usuario con la aplicación.
65. **Persistencia** — Capacidad de conservar datos en disco aunque el servicio se reinicie.
66. **RabbitMQ** — Broker de mensajes que implementa AMQP.
67. **Broker de mensajes** — Intermediario que recibe, almacena y entrega mensajes entre servicios.
68. **AMQP (Advanced Message Queuing Protocol / Protocolo Avanzado de Colas de Mensajes)** — Protocolo abierto de mensajería que define cómo los clientes se comunican con un broker; RabbitMQ lo implementa.
69. **Desacoplar servicios** — Hacer que los servicios no dependan directamente unos de otros, normalmente mediante mensajes.
70. **Colas de tareas** — Listas donde se encolan trabajos para que otro servicio los procese.
71. **Enrutamiento** — Decisión de a qué cola o destino se envía cada mensaje.
72. **Publicación/suscripción (pub/sub)** — Patrón donde un emisor publica mensajes y varios suscriptores los reciben.
73. **Comunicación asíncrona** — El emisor no espera respuesta inmediata del receptor.
74. **Tolerancia a fallos** — Capacidad del sistema para seguir funcionando aunque falle un componente.
75. **Mantenimiento de sistemas** — Monitorizar salud, copias, parches, replicación y recursos de bases de datos y colas.
76. **Monitorización de salud** — Seguimiento de conexiones, uso de disco, memoria, disponibilidad y errores.
77. **Copias de seguridad** — Backups para poder restaurar datos ante pérdida o corrupción.
78. **Parches de seguridad** — Actualizaciones que corrigen vulnerabilidades.
79. **Replicación** — Copia continua de datos entre nodos para alta disponibilidad o lectura.
80. **Failover / conmutación por error** — Cambio automático o manual a un nodo o servicio de respaldo cuando falla el principal.
81. **Recursos** — CPU, memoria, disco, conexiones y otros límites que deben vigilarse para evitar agotamientos.

---

## 5. Observabilidad con Grafana

82. **Grafana** — Plataforma de visualización y observabilidad para crear dashboards y alertas conectadas a fuentes de datos.
83. **Observabilidad** — Capacidad de entender el estado interno de un sistema a partir de sus señales externas.
84. **Fuentes de datos** — Sistemas desde los que Grafana obtiene métricas, logs o trazas.
85. **Prometheus** — Sistema de métricas usado como fuente de datos en Grafana.
86. **Métricas** — Valores numéricos registrados en el tiempo: CPU, latencia, peticiones, errores, etc.
87. **Loki** — Sistema de logs usado como fuente de datos en Grafana.
88. **Logs / registros** — Eventos textuales que dejan rastro de lo ocurrido en un proceso o servicio.
89. **Tempo** — Sistema de trazas usado como fuente de datos en Grafana.
90. **Trazas / traces** — Seguimiento de una petición a través de todos los servicios que participan.
91. **Dashboards** — Cuadros de mando visuales con gráficos y paneles.
92. **Alertas** — Reglas que notifican cuando una métrica o condición supera un umbral.
93. **Estado interno / señales externas** — Idea base de la observabilidad: inferir qué pasa dentro del sistema observando métricas, logs y trazas.
94. **Pilares de observabilidad** — Métricas, logs y trazas.
95. **CPU (Central Processing Unit / Unidad Central de Procesamiento)** — Recurso de cómputo cuyo uso se mide y alerta.
96. **Latencia** — Tiempo que tarda una petición o proceso en responder.
97. **QPS (Queries Per Second / Consultas por Segundo)** — Número de consultas o peticiones procesadas por segundo.
98. **Eventos textuales, rastro de auditoría y contexto** — Características de los logs: describen qué pasó, cuándo y con qué contexto.
99. **Seguimiento de petición** — Reconstrucción del recorrido de una petición entre microservicios.
100. **Cuellos de botella** — Puntos donde el rendimiento se degrada y limita al resto del sistema.

---

## 6. Resolución de incidencias de producción

101. **Incidente de producción** — Evento que degrada o interrumpe un servicio en el entorno real.
102. **Degradación / interrupción** — Pérdida parcial o total de funcionalidad o rendimiento.
103. **Restaurar el servicio** — Primer objetivo ante un incidente: recuperar la operación cuanto antes.
104. **Causa raíz** — Razón última que originó el incidente, no solo el síntoma visible.
105. **Diagnóstico desde el clúster hasta el código** — Combinar inspección de infraestructura y revisión de la aplicación para localizar el fallo.
106. **Inspección de infraestructura** — Revisar pods, nodos, eventos, redes y recursos de Kubernetes.
107. **Pods** — Unidad mínima desplegable en Kubernetes; contiene uno o más contenedores.
108. **Eventos de Kubernetes** — Mensajes del clúster que indican cambios, errores, reinicios, fallos de scheduling, etc.
109. **kubectl describe** — Comando que muestra detalles y eventos de un recurso Kubernetes.
110. **kubectl logs** — Comando que obtiene los logs de un pod o contenedor.
111. **Códigos de salida / exit code** — Número que devuelve un proceso al terminar; indica si acabó bien o con error.
112. **OOMKilled (Out Of Memory Killed / Matado por falta de memoria)** — Estado en el que el sistema mata un contenedor por quedarse sin memoria.
113. **Exit code 137** — Código de salida 137 = 128 + 9; suele indicar terminación forzosa por la señal SIGKILL, típica de OOMKilled.
114. **SIGKILL** — Señal de Unix que termina un proceso de forma forzosa, sin permitirle limpieza.
115. **RCA (Root Cause Analysis / Análisis de Causa Raíz)** — Investigación para encontrar la causa última de un incidente y evitar que se repita.

****************

**Áreas a estudiar:**

- Fundamentos de contenedores y Kubernetes
- Clúster, plano de control, nodos, pods y auto-reparación
- Manifiestos YAML y `kubectl`
- Redes, escalado y almacenamiento en Kubernetes
- AKS y GKE como servicios gestionados
- Entornos: desarrollo, preproducción y producción
- Kustomize: bases, overlays, parches, réplicas, imágenes y variables de entorno
- `kubectl apply -k`
- CI/CD: Integración Continua, Entrega Continua y Despliegue Continuo
- Pipelines: build, tests, construcción de imágenes Docker y despliegue
- Backend PHP: Composer, análisis estático, PHPUnit e imágenes Docker
- Go: compilación, binarios, tests y microservicios
- Webapps: build, tests y despliegue
- Microservicios y comunicación HTTP/mensajería
- MySQL, SQL y bases de datos relacionales
- MongoDB, NoSQL, JSON/BSON y esquema flexible
- Redis: clave-valor, caché, sesiones y persistencia
- RabbitMQ, AMQP, brokers, colas, enrutamiento y pub/sub
- Comunicación asíncrona y tolerancia a fallos
- Mantenimiento: monitorización de salud, copias de seguridad, parches, replicación, failover y recursos
- Observabilidad: métricas, logs y trazas
- Grafana, Prometheus, Loki, Tempo, dashboards y alertas
- Latencia, QPS y cuellos de botella
- Resolución de incidencias de producción
- Diagnóstico desde el clúster hasta el código
- Pods, eventos, `kubectl describe` y `kubectl logs`
- Códigos de salida, OOMKilled, exit code 137 y SIGKILL
- RCA: Análisis de Causa Raíz
- Restauración de servicio y prevención de recurrencias
