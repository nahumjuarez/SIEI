# Desarrollo de SIEI

SIEI es infraestructura estadística general. La metodología y las concordancias de investigaciones consumidoras permanecen fuera del paquete.

- Leer el alcance autorizado y el estado Git antes de editar; preservar cambios ajenos.
- Aplicar KISS, DRY y YAGNI; usar SOLID cuando aporte valor. Mantener contratos explícitos, funciones puras para interpretación, responsabilidades separadas y dependencias mínimas.
- Usar `.venv/Scripts/python.exe` en Windows; no instalar dependencias sin autorización. Desactivar `.pyc` con `-B` y `PYTHONDONTWRITEBYTECODE=1` en pruebas y subprocesos.
- Seguir Red → Green → Refactor para defectos reproducibles. Ejecutar unittest, Ruff check y format --check, coverage con ramas, pip check y git diff --check. Consultar CONTRIBUTING.md para los límites de cada control.
- El proveedor valida identidad/contenido también tras caché y offline. El almacén recibe adquirir(headers) → Descarga, validar(bytes) y describir(bytes). No introducir semántica de una fuente en el núcleo compartido.
- Probar con datos sintéticos y almacenes temporales; bloquear red y credenciales reales en pruebas offline. Las pruebas archivadas son optativas, requieren rutas explícitas y no deben escribir en los originales. Mantener las salidas de coverage fuera de recursos protegidos.
- Conservar bytes, hashes, versiones y snapshots. No migrar, reparar, borrar o regenerar recursos compartidos como efecto secundario de una corrección. Cambiar la interpretación exige versionar el descriptor.
- No inferir identidades, equivalencias, cobertura o comparabilidad científica. Representar incertidumbre y preservar metadata original.
- No leer ni mostrar secretos. No incorporar respuestas privadas, resultados de consumidores, configuraciones sensibles o rutas personales al repositorio.
- Adquisiciones reales, cambios de almacenes compartidos, instalaciones, publicación y operaciones Git sensibles requieren autorización del encargo. La autorización de implementación no implica push, merge, tag o release.
- La libreta personal es externa y opcional; no copiarla ni convertirla en dependencia. Registrar decisiones duraderas en docs/adr y el estado de tareas en docs/ROADMAP.md.
