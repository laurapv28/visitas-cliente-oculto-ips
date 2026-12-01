import os, io, re, hmac, hashlib, unicodedata
from pathlib import Path
from datetime import date
import pandas as pd
import streamlit as st
from supabase import create_client

APP_DIR=Path(__file__).resolve().parent
APP_TITLE="Visitas y Cliente Oculto – IPS Primarias"
BUCKET="visitas-ips"
MATRIX_PATH="catalogos/matriz_ips.xlsx"
SERVICIOS=["MEDICINA GENERAL","ODONTOLOGIA","PSICOLOGIA","PEDIATRIA","GASTROENTEROLOGIA","CIRUGIA GENERAL","MEDICINA INTERNA","NEUROCIRUGIA","ORTOPEDIA","GINECOLOGIA","NEUROLOGIA","UROLOGIA","PSIQUIATRIA","NUTRICION","CARDIOLOGIA","NEFROLOGIA","CIRUGIA VASCULAR PERIFERICA","ENDOCRINOLOGIA","CIRUGIA MAXILOFACIAL","MEDICINA FAMILIAR","OTORRINOLARINGOLOGIA","DERMATOLOGIA","NEUMOLOGIA","OBSTETRICIA","ORTOPEDIA PEDIATRICA","ENDODONCIA","UROLOGIA PEDIATRICA","PLANIFICACION FAMILIAR"]
CITAS=["Le dice al afiliado que no hay citas para ese día","Le solicita al afiliado que espere en sala","La IPS no presta este servicio","Le asigna cita al afiliado en rango de 1 hora","Asignación de cita en rango de 1 a 2 horas","Asignación de cita en rango de 2 a 3 horas","Asignación de cita en rango de 3 a 4 horas","Asignación de cita en rango de 4 a 5 horas o más","No hay usuarios para la auditoría"]
st.set_page_config(page_title=APP_TITLE,page_icon="🏥",layout="wide",initial_sidebar_state="collapsed")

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
    for k in ['auth','role','username','display_name']:st.session_state.pop(k,None)
    st.rerun()
def mins(a,b):
    if a is None or b is None:return None
    x=a.hour*60+a.minute;y=b.hour*60+b.minute;d=y-x
    return d+1440 if d<0 else d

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
                st.dataframe(d.drop(columns=['payload'],errors='ignore'),use_container_width=True,hide_index=True)
                st.download_button('Descargar consolidado CSV',d.drop(columns=['payload'],errors='ignore').to_csv(index=False).encode('utf-8-sig'),'consolidado_visitas_ips.csv','text/csv')
            else:st.info('Aún no hay registros.')
        except Exception:st.error('No fue posible consultar los registros. Ejecuta el SQL de instalación.')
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
                try:client.table('visitas_users').upsert({'username':uname.strip(),'display_name':display.strip(),'salt':salt,'password_hash':digest,'iterations':it,'active':active},on_conflict='username').execute();st.success('Usuario guardado.')
                except Exception:st.error('No fue posible guardar el usuario.')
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

st.caption(f"Usuario: {st.session_state.display_name}")
if st.button('Cerrar sesión',key='logout_user'):logout()
client=db();st.markdown('## Nuevo registro')
st.write('Complete la identificación y seleccione el tipo de actividad para desplegar la ruta correspondiente.')
with st.form('activity_form',clear_on_submit=True):
    st.markdown('<div class="component-label">A. Identificación y enrutamiento</div>',unsafe_allow_html=True)
    c1,c2=st.columns(2)
    with c1:fecha=st.date_input('Fecha de realización de la actividad',date.today(),format='DD/MM/YYYY')
    with c2:codigo_ips=st.text_input('Código interno de la IPS',placeholder='Ingrese el código de la IPS')
    ips,source=lookup(codigo_ips) if codigo_ips.strip() else (None,'')
    if codigo_ips.strip():
        if ips:
            st.success('IPS encontrada en la matriz institucional.')
            x1,x2,x3=st.columns(3)
            x1.text_input('Razón social',ips['razon_social'],disabled=True);x2.text_input('Nombre de IPS / sede',ips['nombre_sede'],disabled=True);x3.text_input('Tipo de IPS',ips['tipo_ips'],disabled=True)
            x4,x5=st.columns(2);x4.text_input('Regional',ips['regional'],disabled=True);x5.text_input('Zonal',ips['zonal'],disabled=True)
            st.caption(' · '.join(v for v in [ips['municipio'],ips['departamento'],ips['direccion']] if v))
        else:st.warning('Código no encontrado en la matriz de IPS activas. Verifique o contacte al administrador.')
    servicio=st.selectbox('Especialidad médica o servicio evaluado',['Seleccione...']+SERVICIOS)
    actividad=st.radio('Tipo de actividad',['Cliente Oculto','Visita'],horizontal=True)
    payload={}
    if actividad=='Cliente Oculto':
        st.markdown('<div class="component-label">B. Ruta Cliente Oculto</div>',unsafe_allow_html=True)
        intentos=st.number_input('Número de intentos realizados en la llamada',1,99,1)
        asesor=st.text_input('Nombre del asesor o personal que contesta la llamada')
        oportunidad=st.number_input('Oportunidad en días hábiles para la atención',0,365,0)
        observaciones=st.text_area('Observaciones generales de Cliente Oculto')
        notificacion=st.radio('Notificación a IPS ante hallazgo',['SI','NO APLICA'],horizontal=True)
        payload={'numero_intentos':int(intentos),'nombre_asesor':asesor.strip(),'oportunidad_dias_habiles':int(oportunidad),'observaciones_cliente_oculto':observaciones.strip(),'notificacion_ips':notificacion}
    else:
        st.markdown('<div class="component-label">C. Ruta Visita · Oportunidad de atención y acceso</div>',unsafe_allow_html=True)
        st.info('Registre las horas en formato de 24 horas. Los tiempos transcurridos se calculan en minutos.')
        waits=[];consults=[];appointments=[]
        max_aff=4 if ips and ips['tipo_ips']=='IPS exclusiva' else 5
        for n in range(1,max_aff+1):
            st.markdown(f'#### Afiliado {n}')
            a,b,c=st.columns(3)
            with a:arrival=st.time_input(f'Hora de llegada · afiliado {n}',value=None,key=f'arr{n}',step=60)
            with b:attend=st.time_input(f'Hora de atención · afiliado {n}',value=None,key=f'att{n}',step=60)
            wait=mins(arrival,attend)
            with c:st.text_input(f'Tiempo de espera · afiliado {n} (min)',value='' if wait is None else str(wait),disabled=True,key=f'wait{n}')
            d,e,f=st.columns(3)
            with d:start=st.time_input(f'Inicio de consulta · afiliado {n}',value=None,key=f'start{n}',step=60)
            with e:end=st.time_input(f'Finalización de consulta · afiliado {n}',value=None,key=f'end{n}',step=60)
            consult=mins(start,end)
            with f:st.text_input(f'Duración de consulta · afiliado {n} (min)',value='' if consult is None else str(consult),disabled=True,key=f'consult{n}')
            waits.append({'afiliado':n,'hora_llegada':arrival.strftime('%H:%M') if arrival else None,'hora_atencion':attend.strftime('%H:%M') if attend else None,'espera_minutos':wait})
            consults.append({'afiliado':n,'hora_inicio':start.strftime('%H:%M') if start else None,'hora_fin':end.strftime('%H:%M') if end else None,'consulta_minutos':consult})
            appointments.append({'afiliado':n,'actuacion':None})
        st.markdown('#### Actuación frente a cita no programada')
        for idx in range(max_aff):appointments[idx]['actuacion']=st.selectbox(f'Actuación · afiliado {idx+1}',CITAS,key=f'cita{idx+1}')
        obs=st.text_area('Observaciones, hallazgos y evidencias del bloque de Oportunidad de atención y acceso')
        payload={'tiempos_espera':waits,'duracion_consulta':consults,'cita_no_programada':appointments,'observaciones_visita':obs.strip()}
    submit=st.form_submit_button('Guardar registro',type='primary',use_container_width=True)
if submit:
    errors=[]
    if not codigo_ips.strip():errors.append('Ingresa el código interno de la IPS.')
    if not ips:errors.append('El código debe corresponder a una IPS activa de la matriz.')
    if servicio=='Seleccione...':errors.append('Selecciona el servicio o especialidad.')
    if actividad=='Cliente Oculto' and not payload['observaciones_cliente_oculto']:errors.append('Registra las observaciones de Cliente Oculto.')
    if errors:
        for msg in errors:st.error(msg)
    else:
        record={'fecha_actividad':fecha.isoformat(),'codigo_ips':ips['codigo_ips'],'razon_social':ips['razon_social'],'nombre_sede':ips['nombre_sede'],'tipo_ips':ips['tipo_ips'],'regional':ips['regional'],'zonal':ips['zonal'],'servicio':servicio,'tipo_actividad':actividad,'usuario':st.session_state.username,'usuario_nombre':st.session_state.display_name,'payload':payload}
        try:client.table('visitas_registros').insert(record).execute();st.success('Registro guardado correctamente.');st.rerun()
        except Exception as e:st.error('No fue posible guardar el registro. Verifica el SQL de instalación.');st.code(str(e))
