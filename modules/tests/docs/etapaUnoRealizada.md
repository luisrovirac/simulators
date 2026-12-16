Listo. El proyecto está terminado y verificado.
Qué tienes
index.html — ábrelo con doble clic (funciona con file://, sin servidor ni dependencias).
Los 5 tests, cada uno con el 100 % del temario (25/25 subtemas):
Test	Tipo	Formato
1	Opción múltiple	25 preguntas
2	Verdadero / falso	25 preguntas
3	Emparejamiento	5 rondas · 25 pares
4	Casos prácticos	25 escenarios
5	Respuesta corta	20 preguntas con palabras clave
El contenido sale de docs/propuestaWorkKubernetesCicdEndtoend.md: AKS/GKE, Kustomize, CI/CD de PHP/Go/webapps, MySQL/MongoDB/Redis/RabbitMQ, observabilidad con Grafana e incidentes en producción.
Funciones
- Corrección al instante o al final (conmutable).
- Resultado global, desglose por bloque y prioridades de repaso por subtema.
- Revisión pregunta a pregunta con explicación y repetir solo las falladas.
- Respuesta corta con respuesta modelo, palabras clave y ajuste manual («La tenía / No la tenía»).
- Temporizador, mapa del test, atajos (1–9, ←, →), tema claro/oscuro, responsive e impresión.
- Temario de repaso con conceptos, comandos y preguntas de entrevista por bloque.
- Progreso guardado en localStorage.
Verificación
- node scripts/validar-cobertura.mjs → t1–t5 al 100 %, matriz de 25 subtemas × 5 tests correcta.
- Smoke test headless → 213 comprobaciones, 0 fallos (los 5 tests respondidos al 100 %, modos instantáneo/final, repetir falladas, páginas estáticas, sin desbordamiento horizontal).
- node --check correcto en los 7 archivos JS; sin TODO/console.log/debugger.
La matriz de cobertura es calculable desde la propia web en #/cobertura: cada pregunta está etiquetada con sus subtemas, así que la cobertura es verificable, no una promesa.
