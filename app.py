# -*- coding: utf-8 -*-

from flask import Flask, render_template, request, redirect, url_for, flash, session

import sqlite3  

import os

import hashlib

import re

from datetime import datetime, timedelta

from functools import wraps
import secrets

import requests  # Reemplaza a smtplib para saltar el bloqueo de PythonAnywhere
import json

from apscheduler.schedulers.background import BackgroundScheduler



# Configuración de rutas dinámica para la base de datos en tu carpeta api

DIRECTORIO_BASE = os.path.dirname(os.path.abspath(__file__))

RUTA_BD = os.path.join(DIRECTORIO_BASE, 'sistema_salud.db')



app = Flask(__name__)

app.secret_key = 'clave_secreta_asistente_personal_permanente'

# Configurar scheduler para ejecutar alertas cada minuto en background
scheduler = BackgroundScheduler()
scheduler.add_job(func=lambda: revisar_y_enviar_alertas(), trigger="interval", seconds=60, id='alertas_job', replace_existing=True)
# Asegurar que el scheduler arranque cuando se importa/ejecuta la app
if not scheduler.running:
    try:
        scheduler.start()
    except Exception:
        # En algunos entornos el scheduler ya puede estar corriendo
        pass



# ============================================

# CONFIGURACIÓN DE SENDGRID (HTTP API)

# ============================================

SENDGRID_API_KEY = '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'

CORREO_REMITENTE = 'victoryaconamg@gmail.com'



# ============================================

# FUNCIONES Y CONFIGURACIÓN DE BASE DE DATOS

# ============================================



def obtener_conexion():

    """Abre la conexión con SQLite y activa las llaves foráneas."""

    conexion = sqlite3.connect(RUTA_BD, timeout=30, check_same_thread=False)

    conexion.execute("PRAGMA foreign_keys = ON;")

    conexion.execute("PRAGMA busy_timeout = 30000;")  # Espera hasta 30 segundos si está bloqueada

    conexion.execute("PRAGMA journal_mode = WAL;")

    conexion.execute("PRAGMA synchronous = NORMAL;")

    conexion.row_factory = sqlite3.Row

    return conexion



def inicializar_base_datos():

    """Crea las tablas necesarias si no existen al arrancar la app."""

    conexion = obtener_conexion()

    cursor = conexion.cursor()

    

    cursor.execute('''

        CREATE TABLE IF NOT EXISTS usuarios (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            nombre_usuario TEXT UNIQUE NOT NULL,

            correo TEXT UNIQUE NOT NULL,

            contrasena TEXT NOT NULL

        )''')

    

    cursor.execute('''

        CREATE TABLE IF NOT EXISTS familiares (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            nombre TEXT NOT NULL,

            relacion TEXT NOT NULL,

            correo TEXT NOT NULL DEFAULT '',

            id_usuario INTEGER NOT NULL DEFAULT 0,

            FOREIGN KEY (id_usuario) REFERENCES usuarios(id) ON DELETE CASCADE

        )''')



    cursor.execute("PRAGMA table_info(familiares)")

    columnas = [fila[1] for fila in cursor.fetchall()]

    if 'correo' not in columnas:

        cursor.execute('ALTER TABLE familiares ADD COLUMN correo TEXT NOT NULL DEFAULT ""')

    if 'id_usuario' not in columnas:

        cursor.execute('ALTER TABLE familiares ADD COLUMN id_usuario INTEGER NOT NULL DEFAULT 0')

    

    cursor.execute('''

        CREATE TABLE IF NOT EXISTS actividades (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            id_familiar INTEGER NOT NULL,

            descripcion TEXT NOT NULL,

            horario TEXT NOT NULL,

            duracion_dias INTEGER DEFAULT 0,

            alerta_enviada INTEGER DEFAULT 0,

            FOREIGN KEY (id_familiar) REFERENCES familiares(id) ON DELETE CASCADE

        )''')

    

    # Migración: agregar columnas de duración y alerta_enviada si no existen

    cursor.execute("PRAGMA table_info(actividades)")

    columnas = [fila[1] for fila in cursor.fetchall()]

    if 'duracion_dias' not in columnas:

        cursor.execute('ALTER TABLE actividades ADD COLUMN duracion_dias INTEGER DEFAULT 0')

    if 'alerta_enviada' not in columnas:

        cursor.execute('ALTER TABLE actividades ADD COLUMN alerta_enviada INTEGER DEFAULT 0')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reset_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL,
            token TEXT UNIQUE NOT NULL,
            expiracion TEXT NOT NULL,
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
        )''')

    

    conexion.commit()

    conexion.close()



inicializar_base_datos()



def encriptar_contrasena(password):

    return hashlib.sha256(password.encode()).hexdigest()
    

def generar_token_restablecimiento():
    """Genera un token URL-safe para restablecimiento de contraseña."""
    # token_urlsafe produce cadenas seguras y aptas para usar en URLs
    return secrets.token_urlsafe(48)



def login_required(func):

    @wraps(func)

    def wrapper(*args, **kwargs):

        if 'usuario_id' not in session:

            flash('Debes iniciar sesión para acceder a esta página.', 'danger')

            return redirect(url_for('vista_login'))

        return func(*args, **kwargs)

    return wrapper



def parse_horario_proximo(horario_texto):

    if not horario_texto:

        return None



    texto = horario_texto.strip()

    fecha = None

    hora = None



    # Intentar formato completo: YYYY-MM-DD HH:MM

    match = re.search(r'(\d{4}-\d{2}-\d{2})\s+(\d{1,2}):(\d{2})', texto)

    if match:

        try:

            fecha_str = match.group(1)

            hora_str = f"{match.group(2)}:{match.group(3)}"

            fecha = datetime.strptime(fecha_str, '%Y-%m-%d').date()

            hora = datetime.strptime(hora_str, '%H:%M').time()

            return datetime.combine(fecha, hora)

        except ValueError:

            pass



    # Intentar solo la fecha YYYY-MM-DD

    match = re.search(r'(\d{4}-\d{2}-\d{2})', texto)

    if match:

        try:

            fecha = datetime.strptime(match.group(1), '%Y-%m-%d').date()

        except ValueError:

            fecha = None

    if fecha is None:

        match = re.search(r'(\d{2}/\d{2}/\d{4})', texto)

        if match:

            try:

                fecha = datetime.strptime(match.group(1), '%d/%m/%Y').date()

            except ValueError:

                fecha = None



    # Intentar extraer la hora

    match = re.search(r'(\d{1,2}:\d{2}\s?[APMapm]{2})', texto)

    if not match:

        match = re.search(r'(\d{1,2}:\d{2})', texto)

    if match:

        hora_text = match.group(1).strip()

        if re.search(r'[APMapm]', hora_text):

            try:

                hora = datetime.strptime(hora_text.upper(), '%I:%M %p').time()

            except ValueError:

                hora = None

        else:

            try:

                hora = datetime.strptime(hora_text, '%H:%M').time()

            except ValueError:

                hora = None



    if fecha is None and hora is None:

        return None



    ahora = datetime.now()

    if fecha is not None and hora is not None:

        return datetime.combine(fecha, hora)

    if fecha is not None:

        return datetime.combine(fecha, datetime.min.time())

    if hora is not None:

        # Para actividades con duración (por ejemplo "3 días a las 15:00"), usar la fecha de hoy.
        if re.search(r'\bd[ií]as\b', texto, re.IGNORECASE):

            return datetime.combine(ahora.date(), hora)

        posible = datetime.combine(ahora.date(), hora)

        if posible < ahora:

            posible = posible + timedelta(days=1)

        return posible



    return None



# ============================================

# MOTOR API HTTP SENDGRID PARA CONTROL DE ALERTAS

# ============================================



def enviar_correo_api(destinatario, nombre_familiar, descripcion_actividad, horario_texto):

    """Despacha correos usando la API HTTP de SendGrid, compatible con el proxy de PythonAnywhere."""

    try:

        url = "https://api.sendgrid.com/v3/mail/send"

        

        headers = {

            "Authorization": f"Bearer {SENDGRID_API_KEY}",

            "Content-Type": "application/json"

        }

        

        # Logo eliminado por solicitud del usuario: no incluir imagen en el correo
        logo_html = ""

        duracion_label = horario_texto
        hora_label = ''
        match = re.search(r'^(\d+\s*d[ií]as)\s+a\s+las\s+(.+)$', horario_texto)
        if match:
            duracion_label = match.group(1)
            hora_label = match.group(2)

        html_body = (

    f"<html><body style='font-family: Arial, sans-serif; color: #333; background-color: #f9f9f9; padding: 20px;'>"

    f"<div style='max-width: 600px; margin: 0 auto; background-color: #ffffff; border: 1px solid #e1e8ed; padding: 30px; border-radius: 12px; box-shadow: 0 2px 8px rgba(0,0,0,0.08);'>"

    f"<p style='font-size: 15px; color: #444; margin-top: 0;'>Este es un recordatorio automático sobre tu siguiente actividad planificada:</p>"

    f"<div style='background-color: #eff6ff; padding: 22px; border-left: 4px solid #3b82f6; margin: 18px 0 22px; border-radius: 18px; box-shadow: inset 0 0 0 1px rgba(59,130,246,0.08);'>"

    f"<p style='margin: 0 0 10px 0; font-size: 16px;'><strong>📌 Tarea:</strong> {descripcion_actividad}</p>"

    f"<p style='margin: 0 0 10px 0; font-size: 16px;'><strong>⏳ Duración:</strong> {duracion_label}</p>"

    f"<p style='margin: 0; font-size: 16px;'><strong>⏰ Hora:</strong> {hora_label if hora_label else duracion_label}</p>"

    f"</div>"

    f"<p style='font-size: 14px; color: #555;'>Gracias por usar Salud Manager. Estaremos pendientes para ayudarte a mantener tu rutina.</p>"

    f"<p style='font-size: 12px; color: #999; margin-top: 30px; text-align: center; border-top: 1px solid #eee; padding-top: 15px;'>"

    f"Este es un mensaje automático generado por Salud Manager. Por favor, no respondas a este correo."

    f"</p>"

    f"</div></body></html>"

)
        
        payload = {
            "personalizations": [{"to": [{"email": destinatario}]}],
            "from": {"email": CORREO_REMITENTE},
            "subject": f"Recordatorio: {descripcion_actividad}",
            "content": [{"type": "text/html", "value": html_body}]
        }

        print(f"📤 Intentando enviar correo a {destinatario}...")
        print(f"📤 Payload preparado para SendGrid")

        # Realiza la petición POST por los puertos web autorizados de PythonAnywhere
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=15)
            # Registrar respuesta para depuración
            try:
                print(f"📥 SendGrid status: {response.status_code}")
                print(f"📥 SendGrid body: {response.text}")
                print(f"📥 SendGrid headers: {response.headers}")
            except Exception:
                pass

            if response.status_code == 202:
                print(f"✅ Correo enviado exitosamente a {destinatario}")
                return True
            else:
                print(f"❌ Error en SendGrid API Código {response.status_code}")
                return False
        except requests.exceptions.RequestException as e:
            print(f"❌ Error de red al llamar a SendGrid: {e}")
            return False

            

    except Exception as e:

        print(f"❌ EXCEPCIÓN AL ENVIAR CORREO: {e}")
        import traceback
        traceback.print_exc()
        return False




def enviar_correo_restablecimiento(destinatario, nombre_usuario, enlace_restablecimiento):
    try:
        url = "https://api.sendgrid.com/v3/mail/send"
        headers = {
            "Authorization": f"Bearer {SENDGRID_API_KEY}",
            "Content-Type": "application/json"
        }
        # Sin logo
        logo_html = ""
        html_body = (
            f"<html><body style='font-family: Arial, sans-serif; color: #333; background-color: #f9f9f9; padding: 20px;'>"
            f"<div style='max-width: 600px; margin: 0 auto; background-color: #ffffff; border: 1px solid #e1e8ed; padding: 30px; border-radius: 8px;'>"
            f"<h2 style='color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px; margin-top: 0;'>🔐 Restablecer contraseña</h2>"
            f"<p style='font-size: 16px; color: #555;'>Hola <strong>{nombre_usuario}</strong>,</p>"
            f"<p style='font-size: 15px; color: #555;'>Recibimos una solicitud para restablecer tu contraseña de Salud Manager.</p>"
            f"<p style='font-size: 15px; color: #555;'>Haz clic en el botón de abajo para crear una nueva contraseña:</p>"
            f"<div style='text-align: center; margin: 20px 0;'>"
            f"<a href='{enlace_restablecimiento}' style='display: inline-block; padding: 12px 24px; background-color: #3498db; color: #fff; text-decoration: none; border-radius: 6px;'>Restablecer contraseña</a>"
            f"</div>"
            f"<p style='font-size: 14px; color: #777;'>Si no solicitaste este restablecimiento, ignora este correo.</p>"
            f"<p style='font-size: 12px; color: #999; margin-top: 30px; text-align: center; border-top: 1px solid #eee; padding-top: 15px;'>"  
            f"Este es un mensaje automático generado por Salud Manager. Por favor, no respondas a este correo."  
            f"</p>"
            f"</div></body></html>"
        )
        payload = {
            "personalizations": [{"to": [{"email": destinatario}]}],
            "from": {"email": CORREO_REMITENTE},
            "subject": "Restablece tu contraseña de Salud Manager",
            "content": [{"type": "text/html", "value": html_body}]
        }
        response = requests.post(url, json=payload, headers=headers)
        if response.status_code == 202:
            return True
        print(f"❌ Error en SendGrid API Código {response.status_code}")
        print(f"❌ Respuesta: {response.text}")
        return False
    except Exception as e:
        print(f"❌ EXCEPCIÓN AL ENVIAR CORREO DE RESTABLECIMIENTO: {e}")
        import traceback
        traceback.print_exc()
        return False


# ============================================

# SISTEMA DE ALERTAS Y TAREAS AUTOMÁTICAS

# ============================================



def revisar_y_enviar_alertas():

    with app.app_context():

        conexion = None

        try:

            conexion = obtener_conexion()

            cursor = conexion.cursor()

            

            # Solo obtener actividades que aún no han enviado alerta

            cursor.execute('''

                SELECT a.id, a.descripcion, a.horario, f.nombre, f.correo 

                FROM actividades a

                JOIN familiares f ON a.id_familiar = f.id

                WHERE a.alerta_enviada = 0

            ''')

            

            actividades = cursor.fetchall()

            ahora = datetime.now()

            print(f"\n⏰ [ALERTA] Revisando {len(actividades)} actividades pendientes a las {ahora.strftime('%H:%M:%S')}")

            

            if not actividades:

                print("ℹ️ No hay actividades pendientes de alerta.")

                return

            

            for act in actividades:

                proximo_horario = parse_horario_proximo(act['horario'])

                

                if proximo_horario:

                    diferencia = (ahora - proximo_horario).total_seconds()

                    print(f"  📌 Actividad: {act['descripcion']} | Próxima: {proximo_horario} | Diferencia (ahora - programado): {diferencia}s")

                    

                    # Enviar cuando el horario programado ya haya llegado o esté en el pasado.

                    if ahora >= proximo_horario:

                        print(f"  ⚡ ¡ALERTA ACTIVADA! Enviando correo a {act['correo']}")

                        # Reservar la actividad como enviada antes de enviar el correo para evitar reenvíos.
                        cursor.execute('UPDATE actividades SET alerta_enviada = 1 WHERE id = ? AND alerta_enviada = 0', (act['id'],))
                        actb = cursor.rowcount
                        conexion.commit()
                        
                        if actb == 0:
                            print(f"  ⚠️ La alerta ya estaba marcada como enviada para la actividad {act['id']}.")
                            continue

                        exito = enviar_correo_api(

                            destinatario=act['correo'],

                            nombre_familiar=act['nombre'],

                            descripcion_actividad=act['descripcion'],

                            horario_texto=act['horario']

                        )

                        if exito:

                            print(f"  ✅ Correo enviado exitosamente a {act['correo']}")

                        else:

                            print(f"  ❌ Error al enviar correo a {act['correo']}. La actividad ya se marcó como enviada para evitar duplicados.")

                            

        except Exception as e:

            print(f"❌ Error en revisar_y_enviar_alertas: {e}")

            import traceback

            traceback.print_exc()

        finally:

            if conexion:

                conexion.close()



def eliminar_actividades_pasadas(conexion):

    cursor = conexion.cursor()

    cursor.execute('SELECT id, horario, alerta_enviada FROM actividades WHERE alerta_enviada = 1')

    ahora = datetime.now()

    expiradas = []

    for fila in cursor.fetchall():

        proximo = parse_horario_proximo(fila['horario'])

        if proximo and proximo < (ahora - timedelta(minutes=2)):

            expiradas.append((fila['id'],))

    if expiradas:

        cursor.executemany('DELETE FROM actividades WHERE id = ?', expiradas)

        conexion.commit()


@app.route('/_debug_send_test', methods=['GET'])
def _debug_send_test():
    email = request.args.get('email') or CORREO_REMITENTE
    print(f"[DEBUG] Enviando correo de prueba a {email}")
    success = enviar_correo_api(destinatario=email, nombre_familiar='Prueba', descripcion_actividad='Correo de prueba', horario_texto='Ahora')
    return ('OK' if success else 'ERROR'), 200



@app.before_request
def ejecutar_alertas():
    # Las alertas ahora se ejecutan via APScheduler cada minuto en background
    # Este hook ya no es necesario, pero se mantiene por compatibilidad
    return



# ============================================

# RUTAS DEL SISTEMA (BACKEND)

# ============================================



@app.route('/')

def vista_login():

    if session.get('usuario_id'):

        return redirect(url_for('vista_panel'))

    return render_template('login.html')



@app.route('/login', methods=['POST'])

def procesar_login():

    usuario = request.form.get('usuario', '').strip()

    contrasena = request.form.get('contrasena', '').strip()

    
    # Validar que no estén vacíos

    if not usuario or not contrasena:

        flash('Por favor completa todos los campos.', 'danger')

        return redirect(url_for('vista_login'))

    pass_encriptada = encriptar_contrasena(contrasena)

    

    conexion = obtener_conexion()

    cursor = conexion.cursor()

    cursor.execute('''

        SELECT * FROM usuarios 

        WHERE (nombre_usuario = ? OR correo = ?) AND contrasena = ?

    ''', (usuario, usuario, pass_encriptada))

    

    cuenta = cursor.fetchone()

    conexion.close()

    

    if cuenta:

        session.clear()

        session['usuario_id'] = cuenta['id']

        session['usuario_nombre'] = cuenta['nombre_usuario']

        return redirect(url_for('vista_panel', seccion='dashboard'))



    flash('Usuario o contraseña incorrectos.', 'danger')

    return redirect(url_for('vista_login'))



@app.route('/logout')

def logout():

    session.clear()

    flash('Sesión cerrada correctamente.', 'success')

    return redirect(url_for('vista_login'))



@app.route('/registro', methods=['GET', 'POST'])

def vista_registro():

    if request.method == 'POST':

        usuario = request.form.get('usuario', '').strip()

        correo = request.form.get('correo', '').strip()

        contrasena = request.form.get('contrasena', '').strip()

        
        # Validar que no estén vacíos

        if not usuario or not correo or not contrasena:

            flash('Por favor completa todos los campos.', 'danger')

            return redirect(url_for('vista_registro'))

        
        # Validar email básico

        if '@' not in correo or '.' not in correo:

            flash('El correo electrónico no es válido.', 'danger')

            return redirect(url_for('vista_registro'))

        
        pass_encriptada = encriptar_contrasena(contrasena)

        

        try:

            conexion = obtener_conexion()

            cursor = conexion.cursor()

            cursor.execute('''

                INSERT INTO usuarios (nombre_usuario, correo, contrasena) 

                VALUES (?, ?, ?)

            ''', (usuario, correo, pass_encriptada))

            conexion.commit()

            conexion.close()

            flash('¡Cuenta creada exitosamente! Inicia sesión ahora.', 'success')

            return redirect(url_for('vista_login'))

        except sqlite3.IntegrityError as e:

            if 'nombre_usuario' in str(e):

                flash('El nombre de usuario ya está en uso.', 'danger')

            elif 'correo' in str(e):

                flash('El correo electrónico ya está registrado.', 'danger')

            else:

                flash('Error al registrar cuenta. Intenta nuevamente.', 'danger')

            return redirect(url_for('vista_registro'))

        except Exception as e:

            import traceback

            error_trace = traceback.format_exc()

            print(f"❌ Error en registro: {e}")

            print(f"Traceback:\n{error_trace}")

            flash(f'Error: {str(e)}', 'danger')

            return redirect(url_for('vista_registro'))

            

    return render_template('registro.html')


@app.route('/olvido', methods=['GET', 'POST'])
def olvido_contrasena():
    if request.method == 'POST':
        correo = request.form.get('correo', '').strip()
        if not correo:
            flash('Ingresa tu correo electrónico.', 'danger')
            return redirect(url_for('olvido_contrasena'))

        conexion = obtener_conexion()
        cursor = conexion.cursor()
        cursor.execute('SELECT * FROM usuarios WHERE correo = ?', (correo,))
        usuario = cursor.fetchone()

        if not usuario:
            conexion.close()
            flash('No existe una cuenta registrada con ese correo.', 'danger')
            return redirect(url_for('olvido_contrasena'))

        cursor.execute('DELETE FROM reset_tokens WHERE usuario_id = ?', (usuario['id'],))
        token = generar_token_restablecimiento()
        expiracion = datetime.now() + timedelta(hours=1)
        cursor.execute(
            'INSERT INTO reset_tokens (usuario_id, token, expiracion) VALUES (?, ?, ?)',
            (usuario['id'], token, expiracion.isoformat())
        )
        conexion.commit()
        conexion.close()

        enlace = url_for('restablecer_contrasena', token=token, _external=True)
        # Depuración: mostrar token y enlace generado
        print(f"DEBUG: Token creado usuario_id={usuario['id']} token={token} expiracion={expiracion.isoformat()} enlace={enlace}")
        exito = enviar_correo_restablecimiento(correo, usuario['nombre_usuario'], enlace)
        if exito:
            flash('Hemos enviado un enlace a tu correo para restablecer la contraseña.', 'success')
        else:
            flash('No se pudo enviar el correo. Intenta nuevamente más tarde.', 'danger')

        return redirect(url_for('vista_login'))

    return render_template('olvido.html')


@app.route('/restablecer/<token>', methods=['GET', 'POST'])
def restablecer_contrasena(token):
    conexion = obtener_conexion()
    cursor = conexion.cursor()
    print(f"DEBUG: Entrada en restablecer_contrasena con token={token}")
    cursor.execute('SELECT * FROM reset_tokens WHERE token = ?', (token,))
    registro = cursor.fetchone()

    if not registro:
        conexion.close()
        flash('Enlace inválido o expirado.', 'danger')
        return redirect(url_for('vista_login'))

    print(f"DEBUG: registro encontrado: {dict(registro) if registro else registro}")
    expiracion = datetime.fromisoformat(registro['expiracion'])
    print(f"DEBUG: expiracion={expiracion.isoformat()} ahora={datetime.now().isoformat()}")
    if expiracion < datetime.now():
        cursor.execute('DELETE FROM reset_tokens WHERE token = ?', (token,))
        conexion.commit()
        conexion.close()
        flash('El enlace ha expirado. Solicita uno nuevo.', 'danger')
        return redirect(url_for('olvido_contrasena'))

    if request.method == 'POST':
        contrasena = request.form.get('contrasena', '').strip()
        confirmar = request.form.get('confirmar', '').strip()

        if not contrasena or not confirmar:
            flash('Completa ambos campos.', 'danger')
            conexion.close()
            return redirect(url_for('restablecer_contrasena', token=token))

        if contrasena != confirmar:
            flash('Las contraseñas no coinciden.', 'danger')
            conexion.close()
            return redirect(url_for('restablecer_contrasena', token=token))

        pass_encriptada = encriptar_contrasena(contrasena)
        cursor.execute('UPDATE usuarios SET contrasena = ? WHERE id = ?', (pass_encriptada, registro['usuario_id']))
        cursor.execute('DELETE FROM reset_tokens WHERE token = ?', (token,))
        conexion.commit()
        conexion.close()

        flash('Contraseña restablecida correctamente. Inicia sesión con tu nueva contraseña.', 'success')
        return redirect(url_for('vista_login'))

    conexion.close()
    return render_template('restablecer.html', token=token)



@app.route('/panel')

@login_required

def vista_panel():

    seccion = request.args.get('seccion', 'dashboard')

    usuario_id = session['usuario_id']

    

    conexion = obtener_conexion()

    cursor = conexion.cursor()

    

    cursor.execute('SELECT * FROM familiares WHERE id_usuario = ?', (usuario_id,))

    lista_familiares = [dict(fila) for fila in cursor.fetchall()]



    cursor.execute('''

        SELECT a.id, a.descripcion, a.horario, f.id AS familiar_id, f.nombre, f.relacion 

        FROM actividades a

        JOIN familiares f ON a.id_familiar = f.id

        WHERE f.id_usuario = ?

    ''', (usuario_id,))

    lista_actividades = [dict(fila) for fila in cursor.fetchall()]

    conexion.close()

    

    actividades_adaptadas = []

    ahora = datetime.now()

    for a in lista_actividades:

        proximidad = parse_horario_proximo(a['horario'])

        actividades_adaptadas.append({

            'id': a['id'],

            'familiar_id': a['familiar_id'],

            'familiar': f"{a['nombre']} ({a['relacion']})",

            'descripcion': a['descripcion'],

            'horario': a['horario'],

            'proximo': proximidad,

            'proximo_iso': proximidad.isoformat() if proximidad else '' ,

            'proximo_date': (proximidad.date().isoformat() if proximidad else '')

        })

    

    actividades_proximas = [a for a in actividades_adaptadas if a['proximo'] and a['proximo'] >= ahora]

    actividades_proximas = sorted(actividades_proximas, key=lambda x: x['proximo'])[:5]

    actividades_fechas = sorted(list({a['proximo_date'] for a in actividades_adaptadas if a.get('proximo_date')}))

    

    return render_template('panel.html', 

                           seccion=seccion, 

                           familiares=lista_familiares,  

                           actividades=actividades_adaptadas,

                           actividades_proximas=actividades_proximas,

                           actividades_fechas=actividades_fechas)



@app.route('/guardar_familiar', methods=['POST'])

@login_required

def guardar_familiar():

    nombre = request.form.get('nombre', '').strip()

    relacion = request.form.get('relacion', '').strip()

    correo = request.form.get('correo', '').strip()

    usuario_id = session['usuario_id']

    

    if nombre and relacion and correo:

        conexion = obtener_conexion()

        cursor = conexion.cursor()

        cursor.execute('INSERT INTO familiares (nombre, relacion, correo, id_usuario) VALUES (?, ?, ?, ?)', (nombre, relacion, correo, usuario_id))

        conexion.commit()

        conexion.close()

        flash('Familiar registrado correctamente.', 'success')

    else:

        flash('Por favor completa todos los campos requeridos.', 'danger')

        return redirect(url_for('vista_panel', seccion='registrar_familiar'))

        

    return redirect(url_for('vista_panel', seccion='consultar'))



@app.route('/guardar_actividad', methods=['POST'])

@login_required

def guardar_actividad():

    familiar_id = request.form.get('familiar_idx')

    descripcion = request.form.get('actividad', '').strip()

    duracion = request.form.get('duracion', '').strip()

    usuario_id = session['usuario_id']



    hora = request.form.get('hora', '').strip()

    if familiar_id and descripcion and duracion and hora:

        try:

            duracion_dias = int(duracion)

            if duracion_dias <= 0:

                raise ValueError()

        except ValueError:

            flash('Ingresa una duración válida en días.', 'danger')

            return redirect(url_for('vista_panel', seccion='registrar_actividad'))


        horario_texto = f"{duracion_dias} días a las {hora}"

        conexion = obtener_conexion()

        cursor = conexion.cursor()

        cursor.execute('SELECT id FROM familiares WHERE id = ? AND id_usuario = ?', (int(familiar_id), usuario_id))

        familiar = cursor.fetchone()

        if not familiar:

            conexion.close()

            flash('El familiar seleccionado no es válido.', 'danger')

            return redirect(url_for('vista_panel', seccion='registrar_actividad'))



        cursor.execute('''

            INSERT INTO actividades (id_familiar, descripcion, horario, duracion_dias) 

            VALUES (?, ?, ?, ?)

        ''', (int(familiar_id), descripcion, horario_texto, duracion_dias))

        conexion.commit()

        conexion.close()

        flash('Actividad registrada correctamente.', 'success')

    else:

        flash('Por favor completa todos los datos de la actividad.', 'danger')

        return redirect(url_for('vista_panel', seccion='registrar_actividad'))

        

    return redirect(url_for('vista_panel', seccion='consultar'))



@app.route('/eliminar_actividad/<int:actividad_id>', methods=['POST'])

@login_required

def eliminar_actividad(actividad_id):

    usuario_id = session['usuario_id']

    conexion = obtener_conexion()

    cursor = conexion.cursor()

    cursor.execute('''

        DELETE FROM actividades 

        WHERE id = ? AND id_familiar IN (SELECT id FROM familiares WHERE id_usuario = ?)

    ''', (actividad_id, usuario_id))

    conexion.commit()

    conexion.close()

    flash('Actividad eliminada correctamente.', 'success')

    return redirect(url_for('vista_panel', seccion='consultar'))



@app.route('/eliminar_familiar/<int:familiar_id>', methods=['POST'])

@login_required

def eliminar_familiar(familiar_id):

    usuario_id = session['usuario_id']

    conexion = obtener_conexion()

    cursor = conexion.cursor()

    cursor.execute('DELETE FROM familiares WHERE id = ? AND id_usuario = ?', (familiar_id, usuario_id))

    conexion.commit()

    conexion.close()

    flash('Familiar eliminado correctamente.', 'success')

    return redirect(url_for('vista_panel', seccion='consultar'))



if __name__ == '__main__':

    inicializar_base_datos()
    
    # Iniciar scheduler de alertas en background
    if not scheduler.running:
        scheduler.start()
    
    app.run(debug=True, port=5000)
