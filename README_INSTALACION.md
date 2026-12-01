# Visitas y Cliente Oculto – IPS Primarias

## Contenido
- `app.py`: Streamlit con acceso administrador/usuario, gestión de usuarios, formulario y consolidado.
- `MATRIZ_ACTUALIZADA.xlsx`: matriz fuente entregada para este desarrollo.
- `supabase_schema_visitas.sql`: esquema de base independiente.
- `requirements.txt`: dependencias.
- Recursos gráficos de Nueva EPS tomados del proyecto RIAS para conservar la línea visual.

## Puesta en marcha
1. Crear un proyecto Supabase nuevo e independiente.
2. Ejecutar `supabase_schema_visitas.sql` en SQL Editor.
3. Crear un repositorio GitHub nuevo y cargar todos los archivos de esta carpeta.
4. Crear una app nueva en Streamlit Cloud desde ese repositorio.
5. En Streamlit > Settings > Secrets, copiar y completar `.streamlit_secrets_example.toml`.
6. Cambiar la contraseña temporal antes de entregar el enlace a usuarios finales.

## Credenciales temporales propuestas
Usuario: `admin_visitas_demo`
Contraseña: `V!s1taS_IPS#7mQ26pL`
Solo funcionarán después de configurarlas en Streamlit Secrets. No están codificadas en `app.py`.

## Catálogo IPS
Se filtra `ESTADO CONTRATO = ACTIVO`; `IPS EXCLUSIVA = SI` se interpreta como IPS exclusiva y `NO` como IPS primaria. Se eliminan los prefijos `REGIONAL` y `ZONAL`. Los códigos duplicados se consolidan conservando el primer registro de la matriz y el administrador ve el conteo de filas duplicadas.

## Alcance y pendientes
- Enrutamiento por `Tipo de actividad`: Cliente Oculto o Visita.
- En Visita, el quinto afiliado se muestra solo para IPS primaria.
- Tiempos calculados automáticamente en minutos; si la hora final es menor que la inicial se interpreta como cruce de medianoche.
- Campos LC-112 a LC-147 implementados según el brief. La matriz/instrumento operativo de visitas sigue pendiente de recepción y validación.
- El brief condiciona el nombre del asesor a que la llamada sea atendida, pero no define un campo independiente de llamada atendida; queda capturado sin validación condicional hasta confirmar el instrumento actual.
- La descarga inicial de registros se ofrece en CSV compatible con Excel. El tablero de indicadores y la exportación XLSX pueden ampliarse en la siguiente iteración.

## Seguridad
Nunca subir `secrets.toml` ni credenciales reales a GitHub. La clave `SUPABASE_SERVICE_ROLE_KEY` debe permanecer únicamente en Streamlit Secrets.
