# Entorno de Servicio en la Nube · Preparación de entrevista

Web app estática (HTML + CSS + JavaScript, sin dependencias ni build) con **15 tests (5 formatos × 3 versiones: A, B y C)** sobre la oferta:

> Operar clústeres AKS/GKE con Kustomize, mejorar pipelines CI/CD de backend PHP, microservicios Go y webapps, mantener MySQL, MongoDB, Redis y RabbitMQ, observabilidad con Grafana y resolver incidencias de producción del clúster al código.

El contenido se basa en [`docs/propuestaWorkKubernetesCicdEndtoend.md`](docs/propuestaWorkKubernetesCicdEndtoend.md).

## Cómo abrirla

- **Doble clic en `index.html`** (funciona con `file://`, sin servidor).
- O servir la carpeta: `npx serve .` y abrir la URL que indique.

El progreso se guarda en `localStorage` del navegador. No hay backend ni servicios externos.

## Los tests

Cada formato tiene tres versiones (1A, 1B, 1C…) con preguntas distintas sobre los mismos subtemas. En opción múltiple y casos prácticos las opciones se barajan en cada intento, repartiendo la posición de la correcta de forma equilibrada entre A–D.

| # | Tipo | Qué mide | Preguntas |
|---|------|----------|-----------|
| 1 | Opción múltiple | Reconocer y elegir la respuesta correcta entre distractores | 25 |
| 2 | Verdadero / falso | Discriminar matices y errores habituales | 25 |
| 3 | Emparejamiento | Relacionar términos con definiciones (5 rondas) | 5 rondas · 25 pares |
| 4 | Casos prácticos | Decidir qué harías ante un escenario real | 25 |
| 5 | Respuesta corta | Explicar con tus palabras, con respuesta modelo y palabras clave | 20 |

**Cada uno de los 15 tests cubre los 25 subtemas del temario (100 %)**. La cobertura no es una afirmación de marketing: cada pregunta está etiquetada con sus subtemas y la app calcula la matriz en tiempo real (`#/cobertura`).

## Funciones

- Corrección **al instante** (con explicación) o **al final**, conmutables.
- Resultado global, desglose **por bloque** y prioridades de repaso por subtema.
- Revisión pregunta a pregunta con tu respuesta, la correcta y la explicación.
- **Repetir solo las falladas**.
- Autoevaluación asistida en respuesta corta (palabras clave + respuesta modelo + ajuste manual).
- En inicio, si una tarjeta tiene una sola acción (Empezar / Repetir), toda la tarjeta es clicable.
- Temporizador, mapa del test, atajos de teclado (`1`–`9`, `←`, `→`).
- Tema claro/oscuro, diseño responsive y estilos de impresión.
- Temario de repaso con conceptos, comandos y preguntas de entrevista por bloque.

## Validar el banco de preguntas

```bash
node scripts/validar-cobertura.mjs
```

Comprueba IDs únicos, campos obligatorios, índices de respuesta válidos, duplicados en emparejamientos, que **los 15 tests cubran los 25 subtemas** y la calidad de las opciones (avisa si la correcta es la más larga en más del 40 % de las preguntas). Falla con código de salida 1 si algo no cuadra.

Prueba funcional en navegador (requiere Chrome o Edge):

```bash
# Windows (PowerShell)
& "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe" --headless=new --disable-gpu `
  --virtual-time-budget=20000 --dump-dom `
  "file:///RUTA/AL/PROYECTO/scripts/smoke-test.html"
```

El bloque `<pre id="resultado">` del DOM volcado muestra los `PASS/FAIL`. El harness responde los cinco tests al 100 %, navega por el temario y la cobertura y comprueba la persistencia.

## Estructura

```
index.html
assets/
  css/styles.css
  js/temario.js          # bloques, 25 subtemas y apuntes de estudio
  js/app.js              # router, sesiones, corrección, cobertura, vistas
  js/data/test1.js       # opción múltiple
  js/data/test2.js       # verdadero / falso
  js/data/test3.js       # emparejamiento
  js/data/test4.js       # casos prácticos
  js/data/test5.js       # respuesta corta
  js/data/testNb.js, testNc.js  # versiones B y C de cada formato
scripts/
  validar-cobertura.mjs  # validación del banco + matriz de cobertura
  smoke-test.html        # prueba funcional headless
docs/
  propuestaWorkKubernetesCicdEndtoend.md
```

## Añadir o editar preguntas

Cada archivo de test hace `window.TESTS.push({...})`. Formato común:

```js
{
  id: "t1q26",
  subtemas: ["s7"],              // ids de assets/js/temario.js
  enunciado: "…",
  explicacion: "…"               // se muestra al corregir
}
```

Según el tipo:

- `opcion_multiple` / `caso_practico`: `opciones: []`, `correcta: <índice>` y, en casos, `contexto`.
- `verdadero_falso`: `correcta: true | false`.
- `emparejamiento`: `parejas: [{ izq, der }]` (cada ronda es una pregunta; los pares se barajan al presentarlos).
- `respuesta_corta`: `modelo` y `claves: ["alternativa1|alternativa2", …]`.

Después de editar, ejecuta el validador. Si añades un subtema, actualiza `TEMARIO.subtemas` y la cobertura exigirá que aparezca en los cinco tests.

## Nota sobre el test de respuesta corta

La corrección automática compara tu texto con las ideas clave (insensible a mayúsculas y acentos). Es una ayuda, no un juez: puedes marcar **«La tenía» / «No la tenía»** para ajustar la nota después de comparar con la respuesta modelo.
