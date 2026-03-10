import pdfplumber
import os
import re
import shutil
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import traceback

# ─── 1. FUNCIÓN DE EXTRACCIÓN ( SE EJECUTA EN PARALELO) ────────────
def extraer_datos_pdf(ruta_pdf):
    """
    Lee el PDF y extrae la placa. 
    Retorna una tupla: (ruta_del_archivo, placa_encontrada_o_error)
    """
    try:
        with pdfplumber.open(ruta_pdf) as pdf:
            texto_completo = ""
            for page in pdf.pages:
                texto_pagina = page.extract_text()
                if texto_pagina:
                    texto_completo += texto_pagina + "\n"

        texto_completo = texto_completo.upper()

        pos_placa = texto_completo.find("PLACA")
        if pos_placa != -1:
            fragmento = texto_completo[pos_placa: pos_placa + 200]
            match = re.search(r'\b([A-Z]{3}[\-\s]?[0-9]{2}[A-Z0-9])\b', fragmento)
            if match:
                return (ruta_pdf, re.sub(r'[\-\s]', '', match.group(1)))

        match_global = re.search(r'\b([A-Z]{3}[\-\s]?[0-9]{2}[A-Z0-9])\b', texto_completo)
        if match_global:
            return (ruta_pdf, re.sub(r'[\-\s]', '', match_global.group(1)))

        return (ruta_pdf, None)

    except Exception as e:
        return (ruta_pdf, f"ERROR: {e}")

# ─── 2. FUNCIÓN PRINCIPAL (ORQUESTADOR Y MANEJO DE ARCHIVOS) ─────────────────
def main():
    try:
        DIRECTORIO_ACTUAL = Path.cwd()

        # CARPETAS
        CARPETA_NOMBRES_CORRECTOS = DIRECTORIO_ACTUAL / "archivos_nombres_correctos"
        CARPETA_NUEVOS            = DIRECTORIO_ACTUAL / "archivos_nuevos"
        CARPETA_RENOMBRADOS       = DIRECTORIO_ACTUAL / "archivos_renombrados_finales"
        CARPETA_NO_ENCONTRADOS    = DIRECTORIO_ACTUAL / "archivos_no_encontrados"

        for carpeta in [CARPETA_NOMBRES_CORRECTOS, CARPETA_NUEVOS,
                        CARPETA_RENOMBRADOS, CARPETA_NO_ENCONTRADOS]:
            carpeta.mkdir(exist_ok=True)

        # ─── FASE 1: INDEXAR VIEJOS ───
        print(f"\n{'='*60}")
        print(f"FASE 1: Indexando archivos en '{CARPETA_NOMBRES_CORRECTOS.name}'...")
        print("⚡ Extrayendo texto usando múltiples núcleos del procesador...")
        print(f"{'='*60}\n")

        mapa_de_placas = {}
        archivos_viejos = sorted([f for f in CARPETA_NOMBRES_CORRECTOS.iterdir() if f.suffix.lower() == '.pdf'])

        if archivos_viejos:
            # MAGIA PARALELA AQUÍ
            with ProcessPoolExecutor(max_workers=max(1, os.cpu_count() - 1)) as executor:
                resultados_viejos = list(executor.map(extraer_datos_pdf, archivos_viejos))
            
            # PROCESAMIENTO SECUENCIAL (Seguro para la consola y la memoria)
            for ruta_vieja, placa in resultados_viejos:
                if placa and not str(placa).startswith("ERROR"):
                    mapa_de_placas[placa] = ruta_vieja.name
                    print(f"  -> Indexada: {placa} ({ruta_vieja.name})")
                elif str(placa).startswith("ERROR"):
                    print(f"  -> ❌ Error en {ruta_vieja.name}: {placa}")
                else:
                    print(f"  -> ⚠️ Sin placa en {ruta_vieja.name}")
        
        print(f"\nTotal placas indexadas: {len(mapa_de_placas)}")

        # ─── FASE 2: PROCESAR NUEVOS ───
        print(f"\n{'='*60}")
        print(f"FASE 2: Procesando archivos en '{CARPETA_NUEVOS.name}'...")
        print("⚡ Extrayendo texto usando múltiples núcleos del procesador...")
        print(f"{'='*60}\n")

        conteo_renombrados    = 0
        conteo_no_encontrados = 0

        FRASES_BASE = ["CORRECCION COLOR", "ACTUALIZACION ONEROSO", "CORRECION SERVICIO", "2024-2025", "2024 2025"]
        FRASES_A_ELIMINAR = [f for frase in FRASES_BASE for f in (frase, frase.replace(" ", "_"), frase.replace(" ", "-"))]
        SUFIJO_NUEVO = " 2025 2026"

        archivos_nuevos = sorted([f for f in CARPETA_NUEVOS.iterdir() if f.suffix.lower() == '.pdf'])

        if not archivos_nuevos:
            print(f"⚠️  No se encontraron archivos PDF en '{CARPETA_NUEVOS.name}'.")

        if archivos_nuevos:
            # MAGIA PARALELA AQUÍ
            with ProcessPoolExecutor(max_workers=max(1, os.cpu_count() - 1)) as executor:
                resultados_nuevos = list(executor.map(extraer_datos_pdf, archivos_nuevos))

            # MOVER ARCHIVOS SECUENCIALMENTE (100% SEGURO PARA EL DISCO DURO)
            for ruta_nueva, placa_nueva in resultados_nuevos:
                if not placa_nueva or str(placa_nueva).startswith("ERROR"):
                    print(f"  -> ⚠️ Moviendo a 'no encontrados': {ruta_nueva.name}")
                    shutil.move(str(ruta_nueva), str(CARPETA_NO_ENCONTRADOS / ruta_nueva.name))
                    conteo_no_encontrados += 1
                    continue

                if placa_nueva in mapa_de_placas:
                    nombre_objetivo    = mapa_de_placas[placa_nueva]
                    nombre_base, ext   = os.path.splitext(nombre_objetivo)
                    nombre_base_limpio = nombre_base

                    for frase in FRASES_A_ELIMINAR:
                        nombre_base_limpio = re.sub(re.escape(frase), "", nombre_base_limpio, flags=re.IGNORECASE)

                    nombre_base_limpio = re.sub(r'[_\-\s]{2,}', '_', nombre_base_limpio).strip(" _-")
                    nuevo_nombre_final  = f"{nombre_base_limpio}{SUFIJO_NUEVO}{ext}"
                    nueva_ruta_completa = CARPETA_RENOMBRADOS / nuevo_nombre_final

                    try:
                        shutil.move(str(ruta_nueva), str(nueva_ruta_completa))
                        print(f"  -> ✅ Renombrado ({placa_nueva}): {nuevo_nombre_final}")
                        conteo_renombrados += 1
                    except Exception as e:
                        print(f"  -> ❌ ERROR moviendo archivo: {e}")
                else:
                    print(f"  -> ⚠️ Sin coincidencia ({placa_nueva}). Moviendo a 'no encontrados'.")
                    shutil.move(str(ruta_nueva), str(CARPETA_NO_ENCONTRADOS / ruta_nueva.name))
                    conteo_no_encontrados += 1

        # ─── RESUMEN FINAL ───
        print(f"\n{'='*60}")
        print("PROCESO COMPLETADO")
        print(f"{'='*60}")
        print(f"  Archivos renombrados exitosamente : {conteo_renombrados}")
        print(f"  Archivos sin coincidencia         : {conteo_no_encontrados}")

    except Exception as error_general:
        print("\n" + "="*60)
        print("❌ OCURRIÓ UN ERROR QUE DETUVO EL PROGRAMA")
        print(f"   Detalle: {error_general}")
        traceback.print_exc()
        print("="*60)

    input("\nPresiona ENTER para cerrar la consola...")

# ─── 3. ARRANQUE SEGURO PARA WINDOWS Y PYINSTALLER ───────────────────────────
if __name__ == '__main__':
    # ESTA LÍNEA ES OBLIGATORIA. EVITA QUE EL .EXE CUBRA LA PANTALLA DE VENTANAS INFINITAS.
    multiprocessing.freeze_support()
    
    print("""
 ██████╗ ██████╗ ██████╗ ███████╗    ██████╗ ██╗   ██╗    ███╗   ███╗ █████╗ ███╗   ██╗ ██████╗ ███████╗██╗     
██╔════╝██╔═══██╗██╔══██╗██╔════╝    ██╔══██╗╚██╗ ██╔╝    ████╗ ████║██╔══██╗████╗  ██║██╔════╝ ██╔════╝██║     
██║     ██║   ██║██║  ██║█████╗      ██████╔╝ ╚████╔╝     ██╔████╔██║███████║██╔██╗ ██║██║  ███╗█████╗  ██║     
██║     ██║   ██║██║  ██║██╔══╝      ██╔══██╗  ╚██╔╝      ██║╚██╔╝██║██╔══██║██║╚██╗██║██║   ██║██╔══╝  ██║     
╚██████╗╚██████╔╝██████╔╝███████╗    ██████╔╝   ██║       ██║ ╚═╝ ██║██║  ██║██║ ╚████║╚██████╔╝███████╗███████╗
 ╚═════╝ ╚═════╝ ╚═════╝ ╚══════╝    ╚═════╝    ╚═╝       ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚══════╝╚══════╝
    """)
    
    main()