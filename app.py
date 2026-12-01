import os, io, re, hmac, hashlib, unicodedata, uuid
from pathlib import Path
from datetime import date
import pandas as pd
import streamlit as st
from supabase import create_client

APP_DIR=Path(__file__).resolve().parent
APP_TITLE="Visitas y Cliente Oculto – IPS Primarias"
BUCKET="visitas-ips"
MAX_IMAGE_BYTES=10*1024*1024  # 10 MB por imagen
MATRIX_PATH="catalogos/matriz_ips.xlsx"
SERVICIOS=["MEDICINA GENERAL","ODONTOLOGIA","PSICOLOGIA","PEDIATRIA","GASTROENTEROLOGIA","CIRUGIA GENERAL","MEDICINA INTERNA","NEUROCIRUGIA","ORTOPEDIA","GINECOLOGIA","NEUROLOGIA","UROLOGIA","PSIQUIATRIA","NUTRICION","CARDIOLOGIA","NEFROLOGIA","CIRUGIA VASCULAR PERIFERICA","ENDOCRINOLOGIA","CIRUGIA MAXILOFACIAL","MEDICINA FAMILIAR","OTORRINOLARINGOLOGIA","DERMATOLOGIA","NEUMOLOGIA","OBSTETRICIA","ORTOPEDIA PEDIATRICA","ENDODONCIA","UROLOGIA PEDIATRICA","PLANIFICACION FAMILIAR"]
CITAS=["Le dice al afiliado que no hay citas para ese día","Le solicita al afiliado que espere en sala","La IPS no presta este servicio","Le asigna cita al afiliado en rango de 1 hora","Asignación de cita en rango de 1 a 2 horas","Asignación de cita en rango de 2 a 3 horas","Asignación de cita en rango de 3 a 4 horas","Asignación de cita en rango de 4 a 5 horas o más","No hay usuarios para la auditoría"]
st.set_page_config(page_title=APP_TITLE,page_icon="🏥",layout="wide",initial_sidebar_state="expanded")

def secret(k):
    try:return st.secrets.get(k,os.getenv(k,""))
    except Exception:return os.getenv(k,"")
@st.cache_resource
def db():
    if not secret('SUPABASE_URL') or not secret('SUPABASE_SERVICE_ROLE_KEY'):
        raise RuntimeError('Configura SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY en Streamlit Secrets.')
    return create_client(secret('SUPABASE_URL'),secret('SUPABASE_SERVICE_ROLE_KEY'))
def clean(v):return '' if v is None or pd.isna(v) else str(v).strip()
def code(v):
    s=clean(v)
    if re.fullmatch(r'\d+\.0',s):s=s[:-2]
    return re.sub(r'\s+','',s)
def norm(v):
    s=clean(v).upper()
    s=''.join(c for c in unicodedata.normalize('NFD',s) if unicodedata.category(c)!='Mn')
    return re.sub(r'\s+',' ',s).strip()
def strip_prefix(v,p):return re.sub(r'^'+re.escape(p)+r'\s*','',clean(v),flags=re.I).strip().upper()
@st.cache_data(ttl=300)
def parse_matrix(raw):
    df=pd.read_excel(io.BytesIO(raw),sheet_name='DATOS_IPS',dtype=str).fillna('')
    df.columns=[re.sub(r'\s+',' ',str(c).strip()).upper() for c in df.columns]
    required=['CODIGO IPS','RAZON SOCIAL','NOMBRE DE LA SEDE','REGIONAL','ZONAL','IPS EXCLUSIVA','ESTADO CONTRATO']
    missing=[c for c in required if c not in df.columns]
    if missing:raise ValueError('Faltan columnas: '+', '.join(missing))
    df['_code']=df['CODIGO IPS'].map(code)
    df=df[(df['_code']!='')&(df['ESTADO CONTRATO'].map(norm)=='ACTIVO')].copy()
    df['tipo_ips']=df['IPS EXCLUSIVA'].map(lambda x:'IPS exclusiva' if norm(x)=='SI' else 'IPS primaria')
    df['regional_limpia']=df['REGIONAL'].map(lambda x:strip_prefix(x,'REGIONAL'))
    df['zonal_limpia']=df['ZONAL'].map(lambda x:strip_prefix(x,'ZONAL'))
    duplicated=int(df['_code'].duplicated(keep=False).sum())
    df=df.drop_duplicates('_code',keep='first')
    rows=[]
    for _,r in df.iterrows():
        rows.append({'codigo_ips':r['_code'],'razon_social':clean(r['RAZON SOCIAL']),'nombre_sede':clean(r['NOMBRE DE LA SEDE']),'tipo_ips':r['tipo_ips'],'regional':clean(r['regional_limpia']),'zonal':clean(r['zonal_limpia']),'departamento':clean(r.get('DEPARTAMENTO')),'municipio':clean(r.get('MUNICIPIO')),'direccion':clean(r.get('DIRECCION IPS')),'id_matriz':clean(r.get('ID - MATRIZ'))})
    return rows,duplicated
@st.cache_data(ttl=300)
def catalog():
    try:
        raw=db().storage.from_(BUCKET).download(MATRIX_PATH)
        if raw:return parse_matrix(bytes(raw)),'Supabase Storage'
    except Exception:pass
    p=APP_DIR/'MATRIZ_ACTUALIZADA.xlsx'
    if p.exists():return parse_matrix(p.read_bytes()),'matriz incluida en el proyecto'
    return ([],0),'no disponible'
def lookup(c):
    (rows,_),src=catalog()
    return next((r for r in rows if r['codigo_ips']==code(c)),None),src
def pw_hash(p,salt=None,it=310000):
    salt=salt or os.urandom(16)
    return salt.hex(),hashlib.pbkdf2_hmac('sha256',p.encode(),salt,it).hex(),it
def pw_ok(p,row):
    try:return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(row['salt']),int(row['iterations'])).hex(),row['password_hash'])
    except Exception:return False
def logout():
    for k in ['auth','role','username','display_name','submission_complete','submission_key','last_saved_record_id']:st.session_state.pop(k,None)
    st.rerun()
def mins(a,b):
    if a is None or b is None or b<a:return None
    return (b.hour*60+b.minute)-(a.hour*60+a.minute)

def fetch_all_rows(client, table_name, order_field, page_size=1000):
    """Lee todas las filas por páginas, evitando el límite predeterminado de la API."""
    rows=[]
    start=0
    while True:
        batch=(client.table(table_name).select('*').order(order_field,desc=True)
               .range(start,start+page_size-1).execute().data or [])
        rows.extend(batch)
        if len(batch)<page_size:
            break
        start+=page_size
    return rows

def build_consolidated_xlsx(rows):
    """Genera el Excel de 51 campos y una hoja separada de evidencias."""
    df=pd.DataFrame(rows)
    evidence_rows=[]
    for rec in rows:
        evidences=rec.get('evidencias_imagenes') or []
        if isinstance(evidences,str):
            try:
                import json
                evidences=json.loads(evidences)
            except Exception:
                evidences=[]
        for item in evidences if isinstance(evidences,list) else []:
            evidence_rows.append({
                'id_registro':rec.get('id_registro'),
                'fecha_actividad':rec.get('campo_01_fecha_actividad'),
                'codigo_ips':rec.get('campo_02_codigo_interno_ips'),
                'razon_social':rec.get('campo_07_razon_social'),
                'nombre_ips_sede':rec.get('campo_08_nombre_ips_sede'),
                'regional':rec.get('campo_05_regional'),
                'zonal':rec.get('campo_06_zonal'),
                'tipo_actividad':rec.get('campo_04_tipo_actividad'),
                'usuario':rec.get('usuario_login'),
                'nombre_archivo':item.get('nombre_archivo'),
                'ruta_storage':item.get('ruta_storage'),
                'tipo_mime':item.get('tipo_mime'),
                'tamano_bytes':item.get('tamano_bytes')
            })
    main_df=df.drop(columns=['evidencias_imagenes'],errors='ignore')
    output=io.BytesIO()
    with pd.ExcelWriter(output,engine='openpyxl') as writer:
        main_df.to_excel(writer,sheet_name='Consolidado 51 campos',index=False)
        pd.DataFrame(evidence_rows,columns=[
            'id_registro','fecha_actividad','codigo_ips','razon_social','nombre_ips_sede',
            'regional','zonal','tipo_actividad','usuario','nombre_archivo','ruta_storage',
            'tipo_mime','tamano_bytes'
        ]).to_excel(writer,sheet_name='Evidencias',index=False)
    output.seek(0)
    return output.getvalue()

# Visual identity copied from the RIAS reference app.
import base64
logo=APP_DIR/'nueva_eps_logo.png'
logo_html=f'<img src="data:image/png;base64,{base64.b64encode(logo.read_bytes()).decode()}" style="height:54px;object-fit:contain">' if logo.exists() else ''
st.markdown("""<style>
:root{--blue:#1D73D8;--navy:#102B50;--text:#1B2F4B;--muted:#61728A}
.stApp{background:#F7F9FC;color:var(--text)}.block-container{max-width:1180px;padding:1.4rem 2rem 5rem}
[data-testid="stHeader"]{background:transparent}[data-testid="stToolbar"]{visibility:hidden;height:0}
.rias-header{display:flex;align-items:center;gap:22px;background:#fff;border:1px solid #E2EAF3;border-radius:18px;padding:16px 22px;margin-bottom:22px;box-shadow:0 6px 24px rgba(16,43,80,.05)}
.rias-title{font-size:22px;font-weight:800;color:#102B50;line-height:1.25}.rias-sub{color:#61728A;font-size:13px;margin-top:5px}
.rias-pill{margin-left:auto;background:#EAF3FF;color:#1D73D8;border-radius:30px;padding:8px 13px;font-size:12px;font-weight:750}
.component-label{background:#EAF3FF;color:#143D70;border-left:5px solid #1D73D8;border-radius:10px;padding:14px 18px;margin:24px 0 14px;font-weight:800;font-size:18px}
.calculated-value{background:#F0F3F7;border:1px solid #DCE4EE;border-radius:8px;padding:11px 12px;min-height:43px;color:#173B65;font-weight:700}
[data-testid="stForm"]{background:transparent;border:0;padding:0}div.stButton>button[kind="primary"]{background:#1D73D8;border-color:#1D73D8;border-radius:10px;font-weight:700}
[data-testid="stMetric"]{background:#fff;border:1px solid #E2EAF3;padding:15px;border-radius:14px}
</style>""",unsafe_allow_html=True)
st.markdown(f'<div class="rias-header">{logo_html}<div><div class="rias-title">{APP_TITLE}</div><div class="rias-sub">Plataforma digital de seguimiento · Nueva EPS</div></div><div class="rias-pill">ACCESO SEGURO</div></div>',unsafe_allow_html=True)

# Login; credentials live only in Streamlit Secrets, never in source control.
if not st.session_state.get('auth'):
    left,right=st.columns([1.15,1],gap='large')
    with left:
        st.markdown('## Bienvenido(a)')
        st.write('Ingrese para registrar visitas de seguimiento y ejercicios de Cliente Oculto a IPS primarias.')
        st.info('El formulario dispone de dos rutas de diligenciamiento. La identificación de la IPS se completa desde la matriz institucional.')
    with right:
        st.markdown('### Ingreso a la plataforma')
        role=st.radio('Tipo de acceso',['Usuario','Administrador'],horizontal=True)
        user=st.text_input('Usuario',placeholder='Usuario asignado')
        password=st.text_input('Contraseña',type='password')
        if st.button('Ingresar',type='primary',use_container_width=True):
            if role=='Administrador':
                au,ap=secret('ADMIN_USER'),secret('ADMIN_PASSWORD')
                if au and ap and user.strip().casefold()==au.strip().casefold() and hmac.compare_digest(password,ap):
                    st.session_state.update(auth=True,role='ADMIN',username=au,display_name='Administrador');st.rerun()
                else:st.error('Usuario o contraseña no válidos.')
            else:
                try:
                    found=db().table('visitas_users').select('*').eq('username',user.strip()).eq('active',True).limit(1).execute().data or []
                    if found and pw_ok(password,found[0]):
                        st.session_state.update(auth=True,role='USER',username=user.strip(),display_name=found[0]['display_name']);st.rerun()
                    else:st.error('Usuario o contraseña no válidos.')
                except Exception:st.error('No fue posible validar el acceso. Revisa la conexión con Supabase.')
    st.stop()

if st.session_state.role=='ADMIN':
    st.caption('Sesión administrativa')
    _,logout_col=st.columns([5,1])
    with logout_col:
        if st.button('Cerrar sesión'):logout()
    t1,t2,t3=st.tabs(['Resumen y registros','Usuarios','Matriz IPS'])
    client=db()
    with t1:
        try:
            records=client.table('visitas_registros').select('*').order('created_at',desc=True).limit(2000).execute().data or []
            d=pd.DataFrame(records);a,b,c=st.columns(3)
            a.metric('Registros',len(records));b.metric('Cliente Oculto',int((d.tipo_actividad=='Cliente Oculto').sum()) if not d.empty else 0);c.metric('Visitas',int((d.tipo_actividad=='Visita').sum()) if not d.empty else 0)
            if not d.empty:
                d['evidencias_imagenes']=d['payload'].apply(lambda p:len((p or {}).get('evidencias_imagenes',[])) if isinstance(p,dict) else 0)
                st.dataframe(d.drop(columns=['payload'],errors='ignore'),use_container_width=True,hide_index=True)
                st.download_button('Descargar registros (CSV)',d.drop(columns=['payload'],errors='ignore').to_csv(index=False).encode('utf-8-sig'),'registros_visitas_ips.csv','text/csv')

                # Administración de registros: eliminar actividad y sus evidencias.
                st.markdown('### Administración de registros')
                record_options = {
                    f"{rec.get('id')} · {rec.get('fecha_actividad')} · {rec.get('codigo_ips')} · {rec.get('tipo_actividad')}": rec
                    for rec in records if rec.get('id') is not None
                }
                if record_options:
                    selected_label = st.selectbox(
                        'Selecciona el registro que deseas eliminar',
                        list(record_options.keys()),
                        key='admin_record_to_delete'
                    )
                    confirm_delete = st.checkbox(
                        'Confirmo que deseo eliminar definitivamente este registro y sus evidencias asociadas.',
                        key='confirm_admin_record_delete'
                    )
                    if st.button('Eliminar registro seleccionado',type='secondary',disabled=not confirm_delete):
                        selected_record = record_options[selected_label]
                        selected_payload = selected_record.get('payload') or {}
                        evidence_items = selected_payload.get('evidencias_imagenes',[]) if isinstance(selected_payload,dict) else []
                        storage_paths = [
                            item.get('ruta_storage') for item in evidence_items
                            if isinstance(item,dict) and item.get('ruta_storage')
                        ]
                        try:
                            # No se borra la fila si primero no se pueden retirar sus archivos.
                            if storage_paths:
                                client.storage.from_(BUCKET).remove(storage_paths)
                            client.table('visitas_registros').delete().eq('id',selected_record['id']).execute()
                            st.success('Registro y evidencias asociadas eliminados correctamente.')
                            st.rerun()
                        except Exception as delete_error:
                            st.error('No fue posible completar la eliminación. El registro se conserva.')
                            st.code(f'{type(delete_error).__name__}: {delete_error}')
                else:
                    st.info('No hay registros disponibles para eliminar.')

                try:
                    consolidated_rows=fetch_all_rows(client,'vw_visitas_consolidado','fecha_hora_carga')
                    if consolidated_rows:
                        consolidated_xlsx=build_consolidated_xlsx(consolidated_rows)
                        st.markdown('### Base consolidada de actividades')
                        st.caption('Incluye los 51 campos del brief, identificación completa de la matriz (regional, zonal, IPS y servicio), tiempos calculados y referencias de evidencias. Los campos de la ruta no diligenciada quedan vacíos.')
                        st.download_button('Descargar consolidado completo (Excel)',consolidated_xlsx,'consolidado_visitas_ips_51_campos.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',type='primary')
                        st.dataframe(pd.DataFrame(consolidated_rows).drop(columns=['evidencias_imagenes'],errors='ignore').head(200),use_container_width=True,hide_index=True)
                    else:
                        st.info('La vista consolidada existe, pero todavía no hay actividades registradas.')
                except Exception as view_error:
                    st.warning('No se pudo consultar la vista consolidada. Ejecuta el SQL de actualización que acompaña esta versión.')
                    st.code(f'{type(view_error).__name__}: {view_error}')
                for rec in records:
                    imgs=(rec.get('payload') or {}).get('evidencias_imagenes',[])
                    if imgs:
                        label=f"Registro {rec.get('id','')} · {rec.get('codigo_ips','')} · {len(imgs)} evidencia(s)"
                        with st.expander(label):
                            for item in imgs:
                                try:
                                    signed=client.storage.from_(BUCKET).create_signed_url(item['ruta_storage'],3600)
                                    signed_url=signed.get('signedURL') or signed.get('signedUrl')
                                    st.caption(f"Archivo en Storage: {item.get('ruta_storage','ruta no disponible')}")
                                    if signed_url: st.link_button(f"Ver {item.get('nombre_archivo','imagen')}",signed_url)
                                    else: st.caption(item.get('nombre_archivo','Imagen')+' (no se pudo generar enlace temporal)')
                                except Exception as e:
                                    st.warning(f"No se pudo abrir {item.get('nombre_archivo','la imagen')}: {e}")
            else:st.info('Aún no hay registros.')
        except Exception as records_error:
            st.error('No fue posible consultar los registros. Revisa la tabla, la vista y los permisos de Supabase.')
            st.code(f'{type(records_error).__name__}: {records_error}')
    with t2:
        st.markdown('### Crear o actualizar usuarios')
        st.caption('Las contraseñas se almacenan con PBKDF2-HMAC-SHA256; nunca quedan guardadas en texto plano.')
        with st.form('new_user'):
            uname=st.text_input('Usuario');display=st.text_input('Nombre completo');p1=st.text_input('Contraseña temporal',type='password');p2=st.text_input('Confirmar contraseña',type='password');active=st.checkbox('Usuario activo',True)
            save=st.form_submit_button('Guardar usuario',type='primary')
        if save:
            if not uname.strip() or not display.strip() or len(p1)<10:st.error('Completa los campos y usa mínimo 10 caracteres.')
            elif p1!=p2:st.error('Las contraseñas no coinciden.')
            else:
                salt,digest,it=pw_hash(p1)
                try:
                    client.table('visitas_users').upsert(
                        {'username':uname.strip(),'display_name':display.strip(),'salt':salt,
                         'password_hash':digest,'iterations':it,'active':active},
                        on_conflict='username'
                    ).execute()
                    st.success('Usuario guardado correctamente.')
                except Exception as user_error:
                    st.error('No fue posible guardar el usuario. Supabase devolvió este detalle:')
                    st.code(f'{type(user_error).__name__}: {user_error}')
        try:
            users=client.table('visitas_users').select('username,display_name,active,created_at').order('created_at',desc=True).execute().data or []
            if users:st.dataframe(pd.DataFrame(users),use_container_width=True,hide_index=True)
        except Exception:pass
    with t3:
        (rows,dups),src=catalog();st.write(f'Fuente: **{src}** · IPS activas únicas: **{len(rows):,}**');st.caption('Filtro aplicado: ESTADO CONTRATO = ACTIVO. Los códigos repetidos se consolidan conservando el primer registro de la matriz.')
        st.metric('Filas involucradas en códigos duplicados',dups)
        up=st.file_uploader('Cargar nueva matriz IPS',type=['xlsx'])
        if up and st.button('Validar y actualizar matriz',type='primary'):
            try:
                checked,dup=parse_matrix(up.getvalue());client.storage.from_(BUCKET).upload(MATRIX_PATH,up.getvalue(),{'content-type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','upsert':'true'});catalog.clear();parse_matrix.clear();st.success(f'Matriz actualizada: {len(checked):,} códigos únicos; filas duplicadas detectadas: {dup}.')
            except Exception as e:st.error(f'No fue posible actualizar: {e}')
    st.stop()

client=db()

# Pantalla de confirmación posterior al guardado. Evita que el usuario vuelva
# a ver el botón de envío y lo presione repetidamente para el mismo registro.
if st.session_state.get('submission_complete'):
    st.markdown('## Registro cargado correctamente')
    st.success('La información de la actividad y sus evidencias se guardaron correctamente en la plataforma.')
    st.markdown('### ¿Qué desea realizar ahora?')
    st.write('Puede iniciar el diligenciamiento de una nueva actividad o finalizar su sesión de trabajo.')
    success_cols=st.columns(2)
    with success_cols[0]:
        if st.button('Registrar otra actividad',type='primary',use_container_width=True):
            auth_values={k:st.session_state.get(k) for k in ('auth','role','username','display_name')}
            st.session_state.clear()
            st.session_state.update(auth_values)
            st.session_state['submission_complete']=False
            st.session_state['submission_key']=str(uuid.uuid4())
            st.rerun()
    with success_cols[1]:
        if st.button('Finalizar sesión',use_container_width=True):
            logout()
    if st.session_state.get('last_saved_record_id'):
        st.caption(f"Referencia del registro: {st.session_state['last_saved_record_id']}")
    st.stop()

# Una llave por cada diligenciamiento. La restricción UNIQUE en Supabase
# impide que un doble envío o reintento cree dos registros iguales.
if not st.session_state.get('submission_key'):
    st.session_state['submission_key']=str(uuid.uuid4())

st.caption(f"Usuario: {st.session_state.display_name}")
if st.button('Cerrar sesión',key='logout_user'):logout()
st.markdown('## Registro de seguimiento a IPS')
st.write('Complete la identificación y seleccione el tipo de actividad para desplegar la ruta correspondiente.')

# BLOQUE A: se conserva deliberadamente igual al archivo original.
st.markdown('<div class="component-label">A. Identificación y enrutamiento</div>',unsafe_allow_html=True)
c1,c2=st.columns(2)
with c1:fecha=st.date_input('Fecha de realización de la actividad',date.today(),format='DD/MM/YYYY')
with c2:codigo_ips=st.text_input('Código interno de la IPS',placeholder='Ingrese el código de la IPS')
ips,source=lookup(codigo_ips) if codigo_ips.strip() else (None,'')
if codigo_ips.strip():
    if ips:
        st.success('IPS encontrada en la matriz institucional.')
        x1,x2,x3=st.columns(3)
        # Keys tied to the current IPS code prevent stale disabled-widget values
        # from a previously entered IPS from remaining on screen.
        ips_key = ips['codigo_ips']
        x1.text_input('Razón social',ips['razon_social'],disabled=True,key=f'ips_razon_{ips_key}')
        x2.text_input('Nombre de IPS / sede',ips['nombre_sede'],disabled=True,key=f'ips_sede_{ips_key}')
        x3.text_input('Tipo de IPS',ips['tipo_ips'],disabled=True,key=f'ips_tipo_{ips_key}')
        x4,x5=st.columns(2)
        x4.text_input('Regional',ips['regional'],disabled=True,key=f'ips_regional_{ips_key}')
        x5.text_input('Zonal',ips['zonal'],disabled=True,key=f'ips_zonal_{ips_key}')
        st.caption(' · '.join(v for v in [ips['municipio'],ips['departamento'],ips['direccion']] if v))
    else:
        st.warning('Código no encontrado en la matriz de IPS activas. Verifique o contacte al administrador.')
servicio=st.selectbox('Especialidad médica o servicio evaluado',['Seleccione...']+SERVICIOS)

# El selector queda fuera del formulario de envío para que el enrutamiento
# cambie inmediatamente al seleccionar Cliente Oculto o Visita.
actividad=st.radio('Tipo de actividad',['Cliente Oculto','Visita'],horizontal=True,key='tipo_actividad_ruta')

payload={}
errors=[]
with st.container():
    if actividad=='Cliente Oculto':
        st.markdown('<div class="component-label">B. Ruta Cliente Oculto</div>',unsafe_allow_html=True)
        st.caption('Campos 11 a 15 · Esta ruta muestra únicamente las preguntas de Cliente Oculto.')
        intentos=st.number_input('11. Número de intentos realizados en la llamada',min_value=1,max_value=99,value=1,step=1)
        asesor=st.text_input('12. Nombre del asesor o personal que contesta la llamada')
        oportunidad=st.number_input('13. Oportunidad en días para la atención (días hábiles)',min_value=0,max_value=365,value=0,step=1)
        observaciones=st.text_area('14. Observaciones generales de Cliente Oculto')
        notificacion=st.radio('15. Notificación a IPS ante hallazgo',['SI','NO APLICA'],horizontal=True)
        payload={
            '11_numero_intentos_llamada':int(intentos),
            '12_nombre_asesor_personal':asesor.strip(),
            '13_oportunidad_atencion_dias_habiles':int(oportunidad),
            '14_observaciones_cliente_oculto':observaciones.strip(),
            '15_notificacion_ips_hallazgo':notificacion
        }
    else:
        st.markdown('<div class="component-label">C. Ruta Visita · Oportunidad de atención y acceso / Tiempo de espera</div>',unsafe_allow_html=True)
        st.caption('Campos 16 a 30 · Los minutos se actualizan inmediatamente al cambiar las horas. Formato de 24 horas; el resultado es automático y no editable.')
        tipo_ips=ips['tipo_ips'] if ips else ''
        max_tiempos=4 if tipo_ips=='IPS exclusiva' else 5
        if not tipo_ips:
            st.warning('Primero ingrese un código de IPS válido para determinar si corresponde a IPS exclusiva o IPS primaria y habilitar el número correcto de afiliados.')
        waits=[]
        wait_values={}
        for n in range(1,max_tiempos+1):
            st.markdown(f'#### Afiliado {n}')
            a,b,c=st.columns(3)
            with a:
                llegada=st.time_input(f'{16+(n-1)*3}. Hora de llegada del afiliado {n}',value=None,key=f'lc{16+(n-1)*3}_llegada',step=60)
            with b:
                atencion=st.time_input(f'{17+(n-1)*3}. Hora de atención del afiliado {n}',value=None,key=f'lc{17+(n-1)*3}_atencion',step=60)
            espera=mins(llegada,atencion) if llegada is not None and atencion is not None and atencion>=llegada else None
            with c:
                st.markdown(f"**{18+(n-1)*3}. Tiempo transcurrido del afiliado {n} en minutos - espera**")
                st.markdown(f"<div class='calculated-value'>{'—' if espera is None else str(espera)+' min'}</div>",unsafe_allow_html=True)
            wait_values[n]={'hora_llegada':llegada.strftime('%H:%M') if llegada else None,'hora_atencion':atencion.strftime('%H:%M') if atencion else None,'espera_minutos':espera}
            waits.append((n,llegada,atencion,espera))

        st.markdown('<div class="component-label">D. Ruta Visita · Oportunidad de atención y acceso / Duración de consulta</div>',unsafe_allow_html=True)
        st.caption('Campos 31 a 45 · La duración se actualiza inmediatamente al cambiar las horas. IPS exclusiva: afiliados 1 a 4. IPS primaria: afiliados 1 a 5.')
        consults=[]
        consult_values={}
        for n in range(1,max_tiempos+1):
            st.markdown(f'#### Afiliado {n}')
            a,b,c=st.columns(3)
            with a:
                inicio=st.time_input(f'{31+(n-1)*3}. Hora de inicio de atención del afiliado {n}',value=None,key=f'lc{31+(n-1)*3}_inicio',step=60)
            with b:
                fin=st.time_input(f'{32+(n-1)*3}. Hora de finalización de la atención del afiliado {n}',value=None,key=f'lc{32+(n-1)*3}_fin',step=60)
            duracion=mins(inicio,fin) if inicio is not None and fin is not None and fin>=inicio else None
            with c:
                st.markdown(f"**{33+(n-1)*3}. Tiempo transcurrido del afiliado {n} en minutos - consulta**")
                st.markdown(f"<div class='calculated-value'>{'—' if duracion is None else str(duracion)+' min'}</div>",unsafe_allow_html=True)
            consult_values[n]={'hora_inicio':inicio.strftime('%H:%M') if inicio else None,'hora_fin':fin.strftime('%H:%M') if fin else None,'consulta_minutos':duracion}
            consults.append((n,inicio,fin,duracion))

        st.markdown('<div class="component-label">E. Ruta Visita · Cita no programada</div>',unsafe_allow_html=True)
        st.caption('Campos 46 a 50 · Para cada afiliado, registra qué ocurrió cuando se solicitó una cita no programada. Selecciona la respuesta observada durante la visita.')
        appointments=[]
        for n in range(1,6):
            act=st.selectbox(f'{45+n}. ¿Qué ocurrió al solicitar una cita no programada para el afiliado {n}?', ['Seleccione...']+CITAS,key=f'lc{45+n}_cita')
            appointments.append({'campo':45+n,'afiliado':n,'actuacion':act})

        obs_visita=st.text_area('51. Observaciones, hallazgos y evidencias del bloque de Oportunidad de atención y acceso')
        st.markdown('**Adjuntar imágenes de evidencia**')
        st.caption('Puedes cargar varias fotografías en JPG, JPEG, PNG o WEBP. Máximo 10 MB por imagen. Las evidencias se almacenan en el bucket privado visitas-ips y quedan asociadas al registro. Solo usuarios autorizados pueden consultarlas desde la plataforma.')
        evidencias_subidas=st.file_uploader(
            'Selecciona fotografías o imágenes de soporte',
            type=['jpg','jpeg','png','webp'],
            accept_multiple_files=True,
            key='evidencias_visita'
        )
        payload={
            'tipo_ips_enrutamiento':tipo_ips,
            'tiempo_espera_afiliados':[
                {'campo_llegada':16+(n-1)*3,'campo_atencion':17+(n-1)*3,'campo_minutos':18+(n-1)*3,'afiliado':n,**wait_values[n]}
                for n in range(1,max_tiempos+1)
            ],
            'duracion_consulta_afiliados':[
                {'campo_inicio':31+(n-1)*3,'campo_fin':32+(n-1)*3,'campo_minutos':33+(n-1)*3,'afiliado':n,**consult_values[n]}
                for n in range(1,max_tiempos+1)
            ],
            'cita_no_programada':appointments,
            '51_observaciones_hallazgos_evidencias':obs_visita.strip()
        }

    # Progreso lateral: cuenta campos visibles con respuesta, sin cambiar el contenido del formulario.
    progress_items=[
        (1,'Fecha de actividad',fecha is not None),
        (2,'Código interno IPS',bool(codigo_ips.strip() and ips)),
        (3,'Tipo de IPS',bool(ips and ips.get('tipo_ips'))),
        (4,'Tipo de actividad',bool(actividad)),
        (5,'Regional',bool(ips and ips.get('regional'))),
        (6,'Zonal',bool(ips and ips.get('zonal'))),
        (7,'Razón social',bool(ips and ips.get('razon_social'))),
        (8,'Nombre IPS / sede',bool(ips and ips.get('nombre_sede'))),
        (9,'Servicio evaluado',servicio!='Seleccione...'),
        (10,'Usuario diligenciante',bool(st.session_state.get('username'))),
    ]
    if actividad=='Cliente Oculto':
        progress_items += [
            (11,'Número de intentos',intentos>=1),
            (12,'Nombre del asesor',bool(asesor.strip())),
            (13,'Oportunidad en días hábiles',oportunidad is not None),
            (14,'Observaciones Cliente Oculto',bool(observaciones.strip())),
            (15,'Notificación a IPS',notificacion in ('SI','NO APLICA')),
        ]
        ruta_label='Cliente Oculto'
    else:
        for n in range(1,max_tiempos+1):
            base_num=16+(n-1)*3
            vals=wait_values[n]
            progress_items.extend([
                (base_num,f'Llegada afiliado {n}',bool(vals['hora_llegada'])),
                (base_num+1,f'Atención afiliado {n}',bool(vals['hora_atencion'])),
                (base_num+2,f'Espera calculada afiliado {n}',vals['espera_minutos'] is not None),
            ])
        for n in range(1,max_tiempos+1):
            base_num=31+(n-1)*3
            vals=consult_values[n]
            progress_items.extend([
                (base_num,f'Inicio consulta afiliado {n}',bool(vals['hora_inicio'])),
                (base_num+1,f'Fin consulta afiliado {n}',bool(vals['hora_fin'])),
                (base_num+2,f'Duración calculada afiliado {n}',vals['consulta_minutos'] is not None),
            ])
        for ap in appointments:
            progress_items.append((ap['campo'],f'Cita no programada afiliado {ap["afiliado"]}',ap['actuacion']!='Seleccione...'))
        progress_items.append((51,'Observaciones y hallazgos',bool(obs_visita.strip())))
        ruta_label='Visita'

    completed_count=sum(1 for _,_,is_done in progress_items if is_done)
    total_count=len(progress_items)
    pending=[item for item in progress_items if not item[2]]
    with st.sidebar:
        st.markdown('### Progreso del diligenciamiento')
        st.caption(f'Ruta activa: **{ruta_label}**')
        st.progress(completed_count/total_count if total_count else 0)
        st.metric('Campos con respuesta',f'{completed_count} de {total_count}')
        st.caption(f'Campos sin respuesta: {len(pending)}')
        if pending:
            st.info(f'Primer campo sin respuesta: **{pending[0][0]}. {pending[0][1]}**')
        else:
            st.success('Todos los campos visibles tienen respuesta.')
        st.caption('El indicador cuenta respuestas visibles; algunos campos pueden quedar vacíos cuando no aplican a la actividad.')

    submit=st.button('Guardar registro',type='primary',use_container_width=True)

if submit:
    if not codigo_ips.strip():
        errors.append('Ingresa el código interno de la IPS.')
    if not ips:
        errors.append('El código debe corresponder a una IPS activa de la matriz.')
    if servicio=='Seleccione...':
        errors.append('Selecciona el servicio o especialidad.')

    if actividad=='Cliente Oculto':
        if not payload.get('14_observaciones_cliente_oculto'):
            errors.append('El campo 14. Observaciones generales de Cliente Oculto es obligatorio.')
    else:
        if not ips:
            errors.append('No se puede determinar el tipo de IPS sin una IPS válida.')
        else:
            for n,llegada,atencion,espera in waits:
                if (llegada is None) != (atencion is None):
                    errors.append(f'Afiliado {n}: registra tanto la hora de llegada como la hora de atención.')
                elif llegada is not None and atencion is not None and atencion<llegada:
                    errors.append(f'Afiliado {n}: la hora de atención debe ser igual o posterior a la hora de llegada.')
            for ap in appointments:
                if ap['actuacion']=='Seleccione...':
                    errors.append(f"Campo {ap['campo']}: selecciona la actuación frente a la cita no programada del afiliado {ap['afiliado']}.")
            for n,inicio,fin,duracion in consults:
                if (inicio is None) != (fin is None):
                    errors.append(f'Afiliado {n}: registra tanto la hora de inicio como la hora de finalización de la consulta.')
                elif inicio is not None and fin is not None and fin<inicio:
                    errors.append(f'Afiliado {n}: la hora de finalización debe ser igual o posterior a la hora de inicio.')

    if errors:
        for msg in errors:
            st.error(msg)
    else:
        record={
            'fecha_actividad':fecha.isoformat(),
            'codigo_ips':ips['codigo_ips'],
            'razon_social':ips['razon_social'],
            'nombre_sede':ips['nombre_sede'],
            'tipo_ips':ips['tipo_ips'],
            'regional':ips['regional'],
            'zonal':ips['zonal'],
            'servicio':servicio,
            'tipo_actividad':actividad,
            'usuario':st.session_state.username,
            'usuario_nombre':st.session_state.display_name,
            'payload':payload,
            'idempotency_key':st.session_state['submission_key']
        }
        uploaded_paths=[]
        try:
            # Primero se cargan las imágenes al bucket privado y se guarda su referencia
            # dentro del JSONB payload del registro.
            if actividad=='Visita' and evidencias_subidas:
                evidencia_meta=[]
                for image_file in evidencias_subidas:
                    image_bytes=image_file.getvalue()
                    if len(image_bytes)>MAX_IMAGE_BYTES:
                        raise ValueError(f'La imagen "{image_file.name}" supera el máximo de 10 MB.')
                    mime=image_file.type or 'application/octet-stream'
                    if mime not in ('image/jpeg','image/png','image/webp'):
                        raise ValueError(f'El archivo "{image_file.name}" no es una imagen JPG, PNG o WEBP válida.')
                    ext=Path(image_file.name).suffix.lower() or '.jpg'
                    safe_name=re.sub(r'[^A-Za-z0-9._-]+','_',Path(image_file.name).name)[:100]
                    storage_path=f"evidencias/{fecha.isoformat()}/{st.session_state.username}/{uuid.uuid4().hex}_{safe_name}"
                    client.storage.from_(BUCKET).upload(
                        storage_path,
                        image_bytes,
                        {'content-type':mime,'upsert':'false'}
                    )
                    uploaded_paths.append(storage_path)
                    evidencia_meta.append({
                        'nombre_archivo':image_file.name,
                        'ruta_storage':storage_path,
                        'tipo_mime':mime,
                        'tamano_bytes':len(image_bytes)
                    })
                payload['evidencias_imagenes']=evidencia_meta
                record['payload']=payload

            try:
                client.table('visitas_registros').insert(record).execute()
                saved_now=True
            except Exception as insert_error:
                # Si el primer envío sí llegó a Supabase pero la respuesta se perdió,
                # el reintento chocará con UNIQUE. Consultamos la llave y lo tratamos
                # como el mismo registro ya guardado, no como un registro nuevo.
                existing=client.table('visitas_registros').select('id').eq('idempotency_key',st.session_state['submission_key']).limit(1).execute().data or []
                if existing:
                    saved_now=True
                    if uploaded_paths:
                        try: client.storage.from_(BUCKET).remove(uploaded_paths)
                        except Exception: pass
                    uploaded_paths=[]
                else:
                    raise insert_error

            if saved_now:
                saved=client.table('visitas_registros').select('id').eq('idempotency_key',st.session_state['submission_key']).limit(1).execute().data or []
                st.session_state['last_saved_record_id']=saved[0]['id'] if saved else ''
                st.session_state['submission_complete']=True
                st.rerun()
        except Exception as e:
            # Si falla el insert, intenta retirar las imágenes ya cargadas para no dejar archivos huérfanos.
            if uploaded_paths:
                try:
                    client.storage.from_(BUCKET).remove(uploaded_paths)
                except Exception:
                    pass
            st.error('No fue posible guardar el registro. Este es el detalle que devuelve Supabase:')
            st.code(f'{type(e).__name__}: {e}')
            if 'bucket' in str(e).lower() or 'storage' in str(e).lower():
                st.info('Verifica que exista el bucket privado \"visitas-ips\" en Supabase Storage.')
            elif 'visitas_registros' in str(e).lower() or 'column' in str(e).lower() or 'permission' in str(e).lower() or 'row-level' in str(e).lower():
                st.info('El detalle apunta a la tabla, sus columnas o sus permisos. Comparte el mensaje técnico sin mostrar claves ni contraseñas para corregirlo.')
