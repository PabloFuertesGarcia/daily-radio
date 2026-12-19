"""Utilidades compartidas: rutas, lectura y escritura de JSON/YAML, fechas."""
import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

import yaml

TZ = ZoneInfo('Europe/Madrid')
RAIZ_WEB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo público
CACHE = os.path.join(RAIZ_WEB, '.cache')   # voz y música generada (no se versiona)
BUILD = os.path.join(RAIZ_WEB, '.build')   # artefactos intermedios de cada ejecución

DIAS = ['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo']
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre']
DIAS_BONITO = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']


def leer_json(path, defecto=None):
    if not os.path.exists(path):
        return defecto
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def escribir_json(path, datos, compacto=False):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        if compacto:
            json.dump(datos, f, ensure_ascii=False, separators=(',', ':'))
        else:
            json.dump(datos, f, ensure_ascii=False, indent=2)
        f.write('\n')


def leer_yaml(path):
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f)


def hoy():
    return dt.datetime.now(TZ).date()


def parse_fecha(s):
    return dt.date.fromisoformat(s) if s else hoy()


def dia_semana(fecha):
    return DIAS[fecha.weekday()]


def titulo_sesion(fecha):
    return f'Sesión del {DIAS_BONITO[fecha.weekday()]} {fecha.day} de {MESES[fecha.month - 1]}'
