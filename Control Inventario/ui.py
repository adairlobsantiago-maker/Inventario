import json
import os
from pathlib import Path
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

try:
    from PIL import Image, ImageDraw, ImageOps
    TIENE_PIL = True
except ImportError:
    TIENE_PIL = False


ANCHO_TARJETA = 225
ALTO_TARJETA = 335
ALTO_IMAGEN = 195
MAX_LADO_GUARDAR = 900

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class InventarioApp:
    def __init__(self, root: ctk.CTk):
        self.root = root
        self.root.title("Control de Inventario")
        self.root.geometry("980x620")
        self.root.minsize(540, 440)

        self.base_dir = Path(__file__).resolve().parent
        bin_nombre = "main.exe" if os.name == "nt" else "main"
        self.bin_haskell = self.base_dir / "haskell" / "build" / bin_nombre
        self.prolog_file = self.base_dir / "prolog" / "reglas.pl"
        self.cache_dir = self.base_dir / ".cache_imgs"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._limpiar_temporal_subida()

        self.items_actuales: list[dict] = []
        self.alertas_actuales: list[dict] = []
        self.filtro_texto: str = ""
        self.cache_ctk_images: dict[tuple[int, int, int], ctk.CTkImage] = {}
        self.tarjetas_widgets: dict[int, ctk.CTkFrame] = {}
        self.ocupado = False

        self._construir_ui()
        self.tarjeta_agregar = self._crear_tarjeta_agregar()

        self.root.bind("<Configure>", self._al_redimensionar)
        self.cargar_inventario(forzar_todo=True)

    def _limpiar_temporal_subida(self):
        temp_subida = self.cache_dir / "subida_temp.png"
        if temp_subida.is_file():
            try:
                temp_subida.unlink()
            except Exception:
                pass

    def _invalidar_cache_imagen(self, item_id: int):
        """Elimina la imagen en caché y sus variantes CTkImage de un producto."""
        ruta_cache = self.cache_dir / f"item_{item_id}.png"
        if ruta_cache.is_file():
            try:
                ruta_cache.unlink()
            except Exception:
                pass

        claves_a_borrar = [k for k in self.cache_ctk_images if k[0] == item_id]
        for clave in claves_a_borrar:
            del self.cache_ctk_images[clave]

    def _construir_ui(self):
        self.root.configure(fg_color=("#f0f2f5", "#121417"))

        header = ctk.CTkFrame(
            self.root,
            height=64,
            corner_radius=14,
            fg_color=("#ffffff", "#1b1f24"),
            border_width=1,
            border_color=("#dce1e7", "#2a3038"),
        )
        header.pack(fill="x", padx=16, pady=(14, 8))
        header.pack_propagate(False)

        ctk.CTkLabel(
            header,
            text="Inventario",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=("#111827", "#f3f4f6"),
        ).pack(side="left", padx=(18, 16))

        self.var_busqueda = tk.StringVar()
        self.var_busqueda.trace_add("write", self._al_cambiar_busqueda)

        self.entrada_buscar = ctk.CTkEntry(
            header,
            textvariable=self.var_busqueda,
            placeholder_text="Buscar producto por nombre...",
            width=260,
            height=36,
            corner_radius=10,
            border_width=1,
        )
        self.entrada_buscar.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            header,
            text="Limpiar",
            width=78,
            height=36,
            corner_radius=10,
            fg_color=("#e5e7eb", "#2b313a"),
            hover_color=("#d1d5db", "#374151"),
            text_color=("#1f2937", "#e5e7eb"),
            command=self._limpiar_busqueda,
        ).pack(side="left")

        self.switch_tema = ctk.CTkSegmentedButton(
            header,
            values=["Oscuro", "Claro"],
            width=120,
            height=32,
            corner_radius=8,
            command=self._cambiar_tema,
        )
        self.switch_tema.set("Oscuro")
        self.switch_tema.pack(side="right", padx=(8, 16))

        self.btn_notificaciones = ctk.CTkButton(
            header,
            text="🔔 0",
            width=64,
            height=34,
            corner_radius=10,
            fg_color=("#e5e7eb", "#2b313a"),
            hover_color=("#d1d5db", "#374151"),
            text_color=("#1f2937", "#f3f4f6"),
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self.abrir_ventana_notificaciones,
        )
        self.btn_notificaciones.pack(side="right", padx=(6, 4))

        self.etiqueta_estado = ctk.CTkLabel(
            header,
            text="Listo",
            font=ctk.CTkFont(size=12),
            text_color=("#6b7280", "#9ca3af"),
        )
        self.etiqueta_estado.pack(side="right", padx=10)

        marco_scroll = ctk.CTkFrame(self.root, fg_color="transparent")
        marco_scroll.pack(fill="both", expand=True, padx=16, pady=(4, 14))

        self.canvas_scroll = tk.Canvas(
            marco_scroll,
            bg="#121417",
            highlightthickness=0,
            bd=0,
        )
        self.scrollbar = ctk.CTkScrollbar(
            marco_scroll,
            orientation="vertical",
            command=self.canvas_scroll.yview,
        )
        self.canvas_scroll.configure(yscrollcommand=self.scrollbar.set)

        self.canvas_scroll.pack(side="left", fill="both", expand=True)

        self.grid_frame = ctk.CTkFrame(self.canvas_scroll, fg_color="transparent")
        self.canvas_scroll.create_window((0, 0), window=self.grid_frame, anchor="nw")

        self.grid_frame.bind("<Configure>", self._actualizar_scroll_region)
        self.canvas_scroll.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas_scroll.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas_scroll.bind_all("<Button-5>", self._on_mousewheel)

    def _cambiar_tema(self, valor: str):
        if valor == "Claro":
            ctk.set_appearance_mode("light")
            self.canvas_scroll.configure(bg="#f0f2f5")
        else:
            ctk.set_appearance_mode("dark")
            self.canvas_scroll.configure(bg="#121417")

    def _actualizar_scroll_region(self, _event=None):
        bbox = self.canvas_scroll.bbox("all")
        if not bbox:
            self.canvas_scroll.configure(scrollregion=(0, 0, 0, 0))
            self.scrollbar.pack_forget()
            return

        x1, y1, x2, y2 = bbox
        self.canvas_scroll.configure(scrollregion=(x1, y1, x2, y2))

        alto_contenido = max(0, y2 - y1)
        alto_visible = max(1, self.canvas_scroll.winfo_height())

        if alto_contenido > alto_visible:
            if not self.scrollbar.winfo_ismapped():
                self.scrollbar.pack(side="right", fill="y", padx=(4, 0))
        else:
            self.canvas_scroll.yview_moveto(0.0)
            if self.scrollbar.winfo_ismapped():
                self.scrollbar.pack_forget()

    def _on_mousewheel(self, event):
        bbox = self.canvas_scroll.bbox("all")
        if not bbox:
            return
        alto_contenido = bbox[3] - bbox[1]
        alto_visible = self.canvas_scroll.winfo_height()
        if alto_contenido <= alto_visible:
            return

        if event.num == 4 or (getattr(event, "delta", 0) > 0):
            paso = -1
        elif event.num == 5 or (getattr(event, "delta", 0) < 0):
            paso = 1
        else:
            return

        top, bottom = self.canvas_scroll.yview()
        if paso < 0 and top <= 0.0:
            self.canvas_scroll.yview_moveto(0.0)
            return
        if paso > 0 and bottom >= 1.0:
            self.canvas_scroll.yview_moveto(max(0.0, 1.0 - (bottom - top)))
            return

        self.canvas_scroll.yview_scroll(paso, "units")

    def _al_redimensionar(self, event=None):
        if event and event.widget is self.root:
            self.root.after_idle(self._acomodar_grid)

    def _al_cambiar_busqueda(self, *_):
        self.filtro_texto = self.var_busqueda.get().strip().lower()
        self._acomodar_grid()

    def _limpiar_busqueda(self):
        self.var_busqueda.set("")

    def _evaluar_alertas_prolog(self, items: list[dict]) -> list[dict]:
        """Consulta prolog/reglas.pl con SWI-Prolog; si no está instalado, usa respaldo."""
        respaldo = [
            {
                "id": int(it["id"]),
                "nombre": str(it["nombre"]),
                "cantidad": int(it["cantidad"]),
                "estado": "agotado" if int(it["cantidad"]) == 0 else "bajo",
            }
            for it in items
            if int(it.get("cantidad", 0)) < 10
        ]

        if not self.prolog_file.is_file():
            return respaldo

        hechos_file = self.cache_dir / "hechos_temp.pl"
        lineas = [":- dynamic item/3.", ":- discontiguous item/3."]
        for it in items:
            nombre_esc = str(it["nombre"]).replace("\\", "\\\\").replace('"', '\\"')
            lineas.append(f'item({int(it["id"])}, "{nombre_esc}", {int(it["cantidad"])}).')

        try:
            hechos_file.write_text("\n".join(lineas) + "\n", encoding="utf-8")
            consulta = (
                f'consult("{self.prolog_file.as_posix()}"),'
                f'consult("{hechos_file.as_posix()}"),'
                'forall(alerta_stock(Id, Nom, Cant, Est), format("~w\t~w\t~w\t~w~n", [Id, Est, Cant, Nom])), halt.'
            )
            proc = subprocess.run(
                ["swipl", "-q", "-g", consulta],
                capture_output=True,
                text=True,
                timeout=4,
            )
            if proc.returncode != 0:
                return respaldo

            alertas_prolog: list[dict] = []
            for linea in proc.stdout.strip().splitlines():
                partes = linea.split("\t", 3)
                if len(partes) == 4:
                    id_txt, est_txt, cant_txt, nom_txt = partes
                    alertas_prolog.append(
                        {
                            "id": int(id_txt),
                            "nombre": nom_txt,
                            "cantidad": int(cant_txt),
                            "estado": est_txt.strip(),
                        }
                    )
            return alertas_prolog
        except Exception:
            return respaldo

    def _actualizar_notificaciones(self):
        total = len(self.alertas_actuales)
        if total > 0:
            self.btn_notificaciones.configure(
                text=f"🔔 {total}",
                fg_color=("#fef3c7", "#78350f"),
                hover_color=("#fde68a", "#92400e"),
                text_color=("#92400e", "#fde68a"),
            )
        else:
            self.btn_notificaciones.configure(
                text="🔔 0",
                fg_color=("#e5e7eb", "#2b313a"),
                hover_color=("#d1d5db", "#374151"),
                text_color=("#1f2937", "#f3f4f6"),
            )

    def abrir_ventana_notificaciones(self):
        modal = ctk.CTkToplevel(self.root)
        modal.title("Alertas de inventario (< 10)")
        self._centrar_modal(modal, 410, 310)
        modal.resizable(False, False)

        ctk.CTkLabel(
            modal,
            text="Productos con menos de 10 unidades",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(pady=(16, 10))

        if not self.alertas_actuales:
            ctk.CTkLabel(
                modal,
                text="Todos los productos tienen 10 o más unidades.",
                font=ctk.CTkFont(size=13),
                text_color=("#6b7280", "#9ca3af"),
            ).pack(expand=True)
        else:
            lista = ctk.CTkScrollableFrame(modal, fg_color="transparent")
            lista.pack(fill="both", expand=True, padx=20, pady=(0, 14))

            for alerta in self.alertas_actuales:
                nombre = alerta["nombre"]
                cant = alerta["cantidad"]
                es_agotado = alerta["estado"] == "agotado" or cant == 0
                estado_txt = "Agotado" if es_agotado else f"Quedan {cant}"

                fila = ctk.CTkFrame(lista, corner_radius=10, fg_color=("#f3f4f6", "#232830"))
                fila.pack(fill="x", pady=4)

                ctk.CTkLabel(
                    fila,
                    text=nombre,
                    font=ctk.CTkFont(size=13, weight="bold"),
                    anchor="w",
                ).pack(side="left", padx=12, pady=8)

                ctk.CTkLabel(
                    fila,
                    text=estado_txt,
                    font=ctk.CTkFont(size=12, weight="bold"),
                    text_color=("#dc2626", "#f87171") if es_agotado else ("#d97706", "#fbbf24"),
                ).pack(side="right", padx=12, pady=8)

        modal.transient(self.root)
        modal.wait_visibility()
        modal.grab_set()

    def _ejecutar_binario(self, args: list[str]) -> tuple[str | None, str | None]:
        if not self.bin_haskell.is_file():
            return None, f"No se encontró el binario en:\n{self.bin_haskell}"
        try:
            proc = subprocess.run(
                [str(self.bin_haskell), *args],
                cwd=str(self.base_dir),
                capture_output=True,
                text=True,
            )
            salida = proc.stdout.strip()
            if proc.returncode != 0:
                err_msg = proc.stderr.strip() or salida or f"Código de salida {proc.returncode}"
                return None, err_msg
            return salida, None
        except Exception as exc:
            return None, str(exc)

    def _correr_haskell_async(self, args: list[str], callback_ui):
        if self.ocupado:
            return
        self.ocupado = True
        self.etiqueta_estado.configure(text="Procesando...")

        def tarea():
            resultado = self._ejecutar_binario(args)
            self.root.after(0, lambda: self._finalizar_tarea(resultado, callback_ui))

        threading.Thread(target=tarea, daemon=True).start()

    def _finalizar_tarea(self, resultado, callback_ui):
        self.ocupado = False
        self.etiqueta_estado.configure(text="Listo")
        callback_ui(resultado[0], resultado[1])

    def cargar_inventario(self, forzar_todo: bool = False):
        if self.ocupado:
            return
        self.ocupado = True
        self.etiqueta_estado.configure(text="Cargando...")

        def tarea_listar_y_cache():
            salida, err = self._ejecutar_binario(["list"])
            if err:
                self.root.after(0, lambda: self._finalizar_carga(None, [], err, forzar_todo))
                return
            try:
                datos = json.loads(salida or "[]")
                if not isinstance(datos, list):
                    if isinstance(datos, dict) and datos.get("error"):
                        self.root.after(
                            0, lambda: self._finalizar_carga(None, [], datos["error"], forzar_todo)
                        )
                        return
                    raise ValueError("La respuesta JSON no es una lista.")
            except Exception as exc:
                self.root.after(
                    0,
                    lambda: self._finalizar_carga(
                        None, [], f"Error leyendo JSON de Haskell:\n{exc}\n\nSalida:\n{salida}", forzar_todo
                    ),
                )
                return

            alertas = self._evaluar_alertas_prolog(datos)

            for item in datos:
                item_id = int(item["id"])
                ruta_cache = self.cache_dir / f"item_{item_id}.png"
                if not ruta_cache.is_file() or ruta_cache.stat().st_size == 0:
                    self._ejecutar_binario(["img", str(item_id), str(ruta_cache)])

            self.root.after(0, lambda: self._finalizar_carga(datos, alertas, None, forzar_todo))

        threading.Thread(target=tarea_listar_y_cache, daemon=True).start()

    def _finalizar_carga(
        self, datos: list[dict] | None, alertas: list[dict], err: str | None, forzar_todo: bool
    ):
        self.ocupado = False
        self.etiqueta_estado.configure(text="Tema")

        if err or datos is None:
            messagebox.showerror("Error al cargar inventario", err or "Error desconocido", parent=self.root)
            return

        ids_nuevos = {int(item["id"]) for item in datos}
        if forzar_todo:
            for widget in list(self.tarjetas_widgets.values()):
                widget.destroy()
            self.tarjetas_widgets.clear()
            self.cache_ctk_images.clear()
        else:
            for item_id in list(self.tarjetas_widgets.keys()):
                if item_id not in ids_nuevos:
                    self.tarjetas_widgets[item_id].destroy()
                    del self.tarjetas_widgets[item_id]

        self.items_actuales = datos
        self.alertas_actuales = alertas
        self._actualizar_notificaciones()

        for item in self.items_actuales:
            self._asegurar_tarjeta(item, forzar_img=forzar_todo)

        self._acomodar_grid()

    def _asegurar_tarjeta(self, item: dict, forzar_img: bool = False):
        item_id = int(item["id"])
        nombre = str(item["nombre"])
        cantidad = int(item["cantidad"])
        ruta_cache = self.cache_dir / f"item_{item_id}.png"
        tiene_img_cache = ruta_cache.is_file() and ruta_cache.stat().st_size > 0
        firma_actual = (nombre, cantidad, tiene_img_cache)

        if item_id in self.tarjetas_widgets and not forzar_img:
            prev = getattr(self.tarjetas_widgets[item_id], "_item_data", None)
            if prev == firma_actual:
                return
            self.tarjetas_widgets[item_id].destroy()
            del self.tarjetas_widgets[item_id]

        if item_id in self.tarjetas_widgets and forzar_img:
            self.tarjetas_widgets[item_id].destroy()
            del self.tarjetas_widgets[item_id]

        tarjeta = self._crear_tarjeta_item(item_id, nombre, cantidad, ruta_cache)
        tarjeta._item_data = firma_actual
        self.tarjetas_widgets[item_id] = tarjeta

    def _redondear_esquinas_superiores(self, img: Image.Image, radio: int) -> Image.Image:
        w, h = img.size
        mascara = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(mascara)
        draw.rounded_rectangle((0, 0, w, h + radio), radius=radio, fill=255)
        salida = img.convert("RGBA")
        salida.putalpha(mascara)
        return salida

    def _obtener_ctk_image(self, item_id: int, ruta_img: Path, ancho: int, alto: int):
        clave = (item_id, ancho, alto)
        if clave in self.cache_ctk_images:
            return self.cache_ctk_images[clave]

        if not TIENE_PIL or not ruta_img.is_file():
            return None

        try:
            with Image.open(ruta_img) as img:
                ajustada = ImageOps.fit(
                    img.convert("RGB"), (ancho, alto), method=Image.Resampling.LANCZOS
                )
                con_bordes = self._redondear_esquinas_superiores(ajustada, radio=14)
                ctk_img = ctk.CTkImage(light_image=con_bordes, dark_image=con_bordes, size=(ancho, alto))
                self.cache_ctk_images[clave] = ctk_img
                return ctk_img
        except Exception:
            return None

    def _preparar_imagen_para_guardar(self, ruta_origen: Path) -> Path:
        if not TIENE_PIL:
            return ruta_origen
        try:
            with Image.open(ruta_origen) as img:
                ancho, alto = img.size
                mayor = max(ancho, alto)
                if mayor <= MAX_LADO_GUARDAR:
                    return ruta_origen

                escala = MAX_LADO_GUARDAR / float(mayor)
                nuevo_tam = (max(1, int(ancho * escala)), max(1, int(alto * escala)))
                redimensionada = img.convert("RGB").resize(nuevo_tam, Image.Resampling.LANCZOS)
                temp_subida = self.cache_dir / "subida_temp.png"
                redimensionada.save(temp_subida, format="PNG", optimize=True)
                return temp_subida
        except Exception:
            return ruta_origen

    def _crear_tarjeta_agregar(self) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            self.grid_frame,
            width=ANCHO_TARJETA,
            height=ALTO_TARJETA,
            corner_radius=16,
            fg_color=("#ffffff", "#1b1f24"),
            border_width=2,
            border_color=("#cbd5e1", "#334155"),
            cursor="hand2",
        )
        card.pack_propagate(False)

        circulo = ctk.CTkFrame(
            card,
            width=68,
            height=68,
            corner_radius=34,
            fg_color=("#e2e8f0", "#262c34"),
        )
        circulo.pack(pady=(68, 16))
        circulo.pack_propagate(False)

        lbl_plus = ctk.CTkLabel(
            circulo,
            text="+",
            font=ctk.CTkFont(size=34, weight="bold"),
            text_color=("#2563eb", "#60a5fa"),
        )
        lbl_plus.pack(expand=True)

        lbl_titulo = ctk.CTkLabel(
            card,
            text="Nuevo elemento",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=("#1e293b", "#f1f5f9"),
        )
        lbl_titulo.pack(pady=(0, 6))

        lbl_sub = ctk.CTkLabel(
            card,
            text="Haz clic para agregar\nun producto al inventario",
            font=ctk.CTkFont(size=12),
            text_color=("#64748b", "#94a3b8"),
            justify="center",
        )
        lbl_sub.pack(pady=(0, 18))

        btn_agregar = ctk.CTkButton(
            card,
            text="Agregar",
            width=120,
            height=34,
            corner_radius=10,
            command=self.abrir_ventana_agregar,
        )
        btn_agregar.pack()

        for widget in (card, circulo, lbl_plus, lbl_titulo, lbl_sub):
            widget.bind("<Button-1>", lambda _e: self.abrir_ventana_agregar())

        return card

    def _crear_tarjeta_item(self, item_id: int, nombre: str, cantidad: int, ruta_img: Path) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            self.grid_frame,
            width=ANCHO_TARJETA,
            height=ALTO_TARJETA,
            corner_radius=16,
            fg_color=("#ffffff", "#1b1f24"),
            border_width=1,
            border_color=("#dce1e7", "#2a3038"),
        )
        card.pack_propagate(False)

        ancho_img = ANCHO_TARJETA - 2
        ctk_img = self._obtener_ctk_image(item_id, ruta_img, ancho_img, ALTO_IMAGEN)

        if ctk_img is not None:
            lbl_img = ctk.CTkLabel(card, text="", image=ctk_img, width=ancho_img, height=ALTO_IMAGEN)
            lbl_img.pack(pady=(1, 0))
        else:
            placeholder = ctk.CTkFrame(
                card,
                width=ancho_img,
                height=ALTO_IMAGEN,
                corner_radius=14,
                fg_color=("#e5e7eb", "#252a32"),
            )
            placeholder.pack(pady=(1, 0))
            placeholder.pack_propagate(False)

            circulo_q = ctk.CTkFrame(
                placeholder,
                width=74,
                height=74,
                corner_radius=37,
                fg_color=("#d1d5db", "#323842"),
            )
            circulo_q.place(relx=0.5, rely=0.5, anchor="center")
            circulo_q.pack_propagate(False)

            ctk.CTkLabel(
                circulo_q,
                text="?",
                font=ctk.CTkFont(size=38, weight="bold"),
                text_color=("#4b5563", "#9ca3af"),
            ).pack(expand=True)

        cuerpo = ctk.CTkFrame(card, fg_color="transparent")
        cuerpo.pack(fill="both", expand=True, padx=14, pady=(10, 12))

        ctk.CTkLabel(
            cuerpo,
            text=nombre,
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=("#111827", "#f3f4f6"),
            anchor="w",
        ).pack(fill="x")

        color_badge = ("#dcfce7", "#14532d") if cantidad >= 10 else (
            ("#fef3c7", "#78350f") if cantidad > 0 else ("#fee2e2", "#7f1d1d")
        )
        color_texto_badge = ("#166534", "#86efac") if cantidad >= 10 else (
            ("#92400e", "#fcd34d") if cantidad > 0 else ("#991b1b", "#fca5a5")
        )

        badge = ctk.CTkLabel(
            cuerpo,
            text=f"  Cantidad: {cantidad}  ",
            height=24,
            corner_radius=8,
            fg_color=color_badge,
            text_color=color_texto_badge,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        badge.pack(anchor="w", pady=(6, 12))

        fila_botones = ctk.CTkFrame(cuerpo, fg_color="transparent")
        fila_botones.pack(fill="x", side="bottom")

        ctk.CTkButton(
            fila_botones,
            text="Editar",
            width=92,
            height=30,
            corner_radius=8,
            fg_color=("#e5e7eb", "#2b313a"),
            hover_color=("#d1d5db", "#374151"),
            text_color=("#1f2937", "#f3f4f6"),
            font=ctk.CTkFont(size=12, weight="bold"),
            command=lambda iid=item_id, nom=nombre, cant=cantidad: self.abrir_ventana_editar(iid, nom, cant),
        ).pack(side="left")

        ctk.CTkButton(
            fila_botones,
            text="Borrar",
            width=92,
            height=30,
            corner_radius=8,
            fg_color=("#fee2e2", "#451a1a"),
            hover_color=("#fecaca", "#7f1d1d"),
            text_color=("#b91c1c", "#fca5a5"),
            font=ctk.CTkFont(size=12, weight="bold"),
            command=lambda iid=item_id, nom=nombre: self.confirmar_eliminar(iid, nom),
        ).pack(side="right")

        return card

    def _acomodar_grid(self):
        for w in self.grid_frame.winfo_children():
            w.grid_forget()

        ancho_disp = max(self.canvas_scroll.winfo_width(), ANCHO_TARJETA + 40)
        paso_x = ANCHO_TARJETA + 24
        columnas = max(1, (ancho_disp - 12) // paso_x)

        filtrados = [
            it
            for it in self.items_actuales
            if not self.filtro_texto or self.filtro_texto in str(it.get("nombre", "")).lower()
        ]

        widgets_a_mostrar = [self.tarjeta_agregar]
        for it in filtrados:
            iid = int(it["id"])
            if iid in self.tarjetas_widgets:
                widgets_a_mostrar.append(self.tarjetas_widgets[iid])

        for idx, widget in enumerate(widgets_a_mostrar):
            fila = idx // columnas
            col = idx % columnas
            widget.grid(row=fila, column=col, padx=12, pady=12, sticky="nw")

        self.grid_frame.update_idletasks()
        self._actualizar_scroll_region()

    def _validar_campos(self, nombre: str, cantidad_txt: str, parent):
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            messagebox.showwarning("Nombre inválido", "El nombre no puede estar vacío.", parent=parent)
            return None
        try:
            cantidad = int(cantidad_txt.strip())
            if cantidad < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning(
                "Cantidad inválida", "Ingresa un número entero mayor o igual a 0.", parent=parent
            )
            return None
        return nombre_limpio, cantidad

    def _centrar_modal(self, modal: ctk.CTkToplevel, ancho: int, alto: int):
        self.root.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() // 2) - (ancho // 2)
        y = self.root.winfo_y() + (self.root.winfo_height() // 2) - (alto // 2)
        modal.geometry(f"{ancho}x{alto}+{x}+{y}")

    def abrir_ventana_agregar(self):
        modal = ctk.CTkToplevel(self.root)
        modal.title("Agregar elemento")
        self._centrar_modal(modal, 390, 340)
        modal.resizable(False, False)

        ruta_img_var = tk.StringVar(value="")

        ctk.CTkLabel(
            modal, text="Nuevo elemento", font=ctk.CTkFont(size=18, weight="bold")
        ).pack(pady=(18, 12))

        ctk.CTkLabel(modal, text="Nombre del producto:", anchor="w").pack(fill="x", padx=28)
        ent_nombre = ctk.CTkEntry(modal, height=34, placeholder_text="Ej. Playera negra")
        ent_nombre.pack(fill="x", padx=28, pady=(4, 10))

        ctk.CTkLabel(modal, text="Cantidad inicial:", anchor="w").pack(fill="x", padx=28)
        ent_cantidad = ctk.CTkEntry(modal, height=34, placeholder_text="Ej. 25")
        ent_cantidad.pack(fill="x", padx=28, pady=(4, 10))

        ctk.CTkLabel(modal, text="Imagen del producto (opcional):", anchor="w").pack(fill="x", padx=28)
        fila_img = ctk.CTkFrame(modal, fg_color="transparent")
        fila_img.pack(fill="x", padx=28, pady=(4, 16))

        lbl_archivo = ctk.CTkLabel(
            fila_img,
            text="Opcional (mostrará '?')",
            height=34,
            corner_radius=8,
            fg_color=("#e5e7eb", "#262c34"),
            text_color=("#4b5563", "#9ca3af"),
            anchor="w",
            padx=10,
        )
        lbl_archivo.pack(side="left", fill="x", expand=True, padx=(0, 8))

        def elegir_img():
            archivo = filedialog.askopenfilename(
                parent=modal,
                title="Seleccionar imagen",
                filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.webp *.gif"), ("Todos", "*.*")],
            )
            if archivo:
                ruta_img_var.set(archivo)
                lbl_archivo.configure(
                    text=os.path.basename(archivo),
                    text_color=("#111827", "#f3f4f6"),
                )

        ctk.CTkButton(
            fila_img,
            text="Buscar",
            width=82,
            height=34,
            corner_radius=8,
            command=elegir_img,
        ).pack(side="right")

        def guardar(_e=None):
            validado = self._validar_campos(ent_nombre.get(), ent_cantidad.get(), modal)
            if not validado:
                return
            nombre, cantidad = validado
            ruta_raw = ruta_img_var.get().strip()
            tiene_imagen = bool(ruta_raw)

            if tiene_imagen and not os.path.isfile(ruta_raw):
                messagebox.showwarning(
                    "Imagen inválida", "El archivo seleccionado no existe.", parent=modal
                )
                return

            ruta_a_enviar = (
                str(self._preparar_imagen_para_guardar(Path(ruta_raw))) if tiene_imagen else ""
            )
            modal.destroy()

            def al_guardar(salida, err):
                if err:
                    self._limpiar_temporal_subida()
                    messagebox.showerror("Error al guardar", err, parent=self.root)
                    return
                try:
                    resp = json.loads(salida or "{}")
                except Exception as exc:
                    self._limpiar_temporal_subida()
                    messagebox.showerror("Error JSON", str(exc), parent=self.root)
                    return

                if not resp.get("ok"):
                    self._limpiar_temporal_subida()
                    messagebox.showerror(
                        "Error en Haskell", resp.get("error", "Error desconocido"), parent=self.root
                    )
                    return

                nuevo_id = int(resp["id"])
                if ruta_a_enviar:
                    try:
                        ruta_cache = self.cache_dir / f"item_{nuevo_id}.png"
                        if TIENE_PIL:
                            with Image.open(ruta_a_enviar) as img:
                                img.convert("RGB").save(ruta_cache, format="PNG")
                        else:
                            ruta_cache.write_bytes(Path(ruta_a_enviar).read_bytes())
                    except Exception:
                        pass
                self._limpiar_temporal_subida()
                self.cargar_inventario(forzar_todo=False)

            args_haskell = (
                ["add", nombre, str(cantidad), ruta_a_enviar]
                if ruta_a_enviar
                else ["add", nombre, str(cantidad)]
            )
            self._correr_haskell_async(args_haskell, al_guardar)

        ent_cantidad.bind("<Return>", guardar)
        ctk.CTkButton(
            modal,
            text="Guardar elemento",
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=guardar,
        ).pack(fill="x", padx=28, pady=(0, 14))

        modal.transient(self.root)
        modal.wait_visibility()
        modal.grab_set()
        ent_nombre.focus_set()

    def abrir_ventana_editar(self, item_id: int, nombre_actual: str, cantidad_actual: int):
        modal = ctk.CTkToplevel(self.root)
        modal.title("Editar elemento")
        self._centrar_modal(modal, 380, 345)
        modal.resizable(False, False)

        ruta_cache = self.cache_dir / f"item_{item_id}.png"
        tiene_img_inicial = ruta_cache.is_file() and ruta_cache.stat().st_size > 0
        accion_img = {"tipo": "mantener", "ruta": ""}

        ctk.CTkLabel(
            modal, text=f"Editar producto #{item_id}", font=ctk.CTkFont(size=17, weight="bold")
        ).pack(pady=(16, 10))

        ctk.CTkLabel(modal, text="Nombre:", anchor="w").pack(fill="x", padx=28)
        ent_nombre = ctk.CTkEntry(modal, height=34)
        ent_nombre.insert(0, nombre_actual)
        ent_nombre.pack(fill="x", padx=28, pady=(4, 10))

        ctk.CTkLabel(modal, text="Cantidad:", anchor="w").pack(fill="x", padx=28)
        ent_cantidad = ctk.CTkEntry(modal, height=34)
        ent_cantidad.insert(0, str(cantidad_actual))
        ent_cantidad.pack(fill="x", padx=28, pady=(4, 10))

        ctk.CTkLabel(modal, text="Imagen del producto:", anchor="w").pack(fill="x", padx=28)
        lbl_estado_img = ctk.CTkLabel(
            modal,
            text="Imagen actual guardada" if tiene_img_inicial else "Sin imagen (mostrará '?')",
            font=ctk.CTkFont(size=12),
            text_color=("#4b5563", "#9ca3af"),
            anchor="w",
        )
        lbl_estado_img.pack(fill="x", padx=28, pady=(2, 6))

        fila_img = ctk.CTkFrame(modal, fg_color="transparent")
        fila_img.pack(fill="x", padx=28, pady=(0, 14))

        def cambiar_imagen():
            archivo = filedialog.askopenfilename(
                parent=modal,
                title="Seleccionar nueva imagen",
                filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.webp *.gif"), ("Todos", "*.*")],
            )
            if archivo:
                accion_img["tipo"] = "cambiar"
                accion_img["ruta"] = archivo
                lbl_estado_img.configure(
                    text=f"Nueva: {os.path.basename(archivo)}",
                    text_color=("#2563eb", "#60a5fa"),
                )

        def quitar_imagen():
            accion_img["tipo"] = "quitar"
            accion_img["ruta"] = ""
            lbl_estado_img.configure(
                text="Se quitará la imagen (mostrará '?')",
                text_color=("#d97706", "#fbbf24"),
            )

        ctk.CTkButton(
            fila_img,
            text="Cambiar imagen",
            height=32,
            corner_radius=8,
            command=cambiar_imagen,
        ).pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            fila_img,
            text="Quitar imagen",
            height=32,
            corner_radius=8,
            fg_color=("#fee2e2", "#451a1a"),
            hover_color=("#fecaca", "#7f1d1d"),
            text_color=("#b91c1c", "#fca5a5"),
            command=quitar_imagen,
        ).pack(side="right", fill="x", expand=True, padx=(6, 0))

        def guardar_cambios(_e=None):
            validado = self._validar_campos(ent_nombre.get(), ent_cantidad.get(), modal)
            if not validado:
                return
            nombre, cantidad = validado
            tipo_img = accion_img["tipo"]
            ruta_raw = accion_img["ruta"]

            if tipo_img == "cambiar" and (not ruta_raw or not os.path.isfile(ruta_raw)):
                messagebox.showwarning(
                    "Imagen inválida", "El archivo seleccionado no existe.", parent=modal
                )
                return

            ruta_a_enviar = (
                str(self._preparar_imagen_para_guardar(Path(ruta_raw))) if tipo_img == "cambiar" else ""
            )
            modal.destroy()

            def aplicar_cambio_imagen():
                if tipo_img == "mantener":
                    self.cargar_inventario(forzar_todo=False)
                    return

                if tipo_img == "quitar":
                    def al_quitar(salida_q, err_q):
                        if err_q:
                            messagebox.showerror("Error al quitar imagen", err_q, parent=self.root)
                            return
                        try:
                            resp_q = json.loads(salida_q or "{}")
                        except Exception as exc_q:
                            messagebox.showerror("Error JSON", str(exc_q), parent=self.root)
                            return
                        if not resp_q.get("ok"):
                            messagebox.showerror(
                                "Error en Haskell",
                                resp_q.get("error", "Error desconocido"),
                                parent=self.root,
                            )
                            return
                        self._invalidar_cache_imagen(item_id)
                        self.cargar_inventario(forzar_todo=False)

                    self._correr_haskell_async(["clear_img", str(item_id)], al_quitar)
                    return

                if tipo_img == "cambiar":
                    def al_cambiar(salida_c, err_c):
                        self._limpiar_temporal_subida()
                        if err_c:
                            messagebox.showerror("Error al cambiar imagen", err_c, parent=self.root)
                            return
                        try:
                            resp_c = json.loads(salida_c or "{}")
                        except Exception as exc_c:
                            messagebox.showerror("Error JSON", str(exc_c), parent=self.root)
                            return
                        if not resp_c.get("ok"):
                            messagebox.showerror(
                                "Error en Haskell",
                                resp_c.get("error", "Error desconocido"),
                                parent=self.root,
                            )
                            return
                        try:
                            self._invalidar_cache_imagen(item_id)
                            nueva_cache = self.cache_dir / f"item_{item_id}.png"
                            if TIENE_PIL:
                                with Image.open(ruta_a_enviar) as img:
                                    img.convert("RGB").save(nueva_cache, format="PNG")
                            else:
                                nueva_cache.write_bytes(Path(ruta_a_enviar).read_bytes())
                        except Exception:
                            pass
                        self.cargar_inventario(forzar_todo=False)

                    self._correr_haskell_async(["set_img", str(item_id), ruta_a_enviar], al_cambiar)

            def al_editar(salida, err):
                if err:
                    self._limpiar_temporal_subida()
                    messagebox.showerror("Error al editar", err, parent=self.root)
                    return
                try:
                    resp = json.loads(salida or "{}")
                except Exception as exc:
                    self._limpiar_temporal_subida()
                    messagebox.showerror("Error JSON", str(exc), parent=self.root)
                    return
                if not resp.get("ok"):
                    self._limpiar_temporal_subida()
                    messagebox.showerror(
                        "Error en Haskell", resp.get("error", "Error desconocido"), parent=self.root
                    )
                    return
                aplicar_cambio_imagen()

            self._correr_haskell_async(["update", str(item_id), nombre, str(cantidad)], al_editar)

        ent_cantidad.bind("<Return>", guardar_cambios)
        ctk.CTkButton(
            modal,
            text="Actualizar cambios",
            height=36,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=guardar_cambios,
        ).pack(fill="x", padx=28)

        modal.transient(self.root)
        modal.wait_visibility()
        modal.grab_set()
        ent_nombre.focus_set()

    def confirmar_eliminar(self, item_id: int, nombre: str):
        seguro = messagebox.askyesno(
            "Confirmar eliminación",
            f"¿Eliminar '{nombre}' (ID {item_id}) del inventario?",
            parent=self.root,
        )
        if not seguro:
            return

        def al_eliminar(salida, err):
            if err:
                messagebox.showerror("Error al eliminar", err, parent=self.root)
                return
            try:
                resp = json.loads(salida or "{}")
            except Exception as exc:
                messagebox.showerror("Error JSON", str(exc), parent=self.root)
                return
            if not resp.get("ok"):
                messagebox.showerror(
                    "Error en Haskell", resp.get("error", "Error desconocido"), parent=self.root
                )
                return

            self._invalidar_cache_imagen(item_id)
            self.cargar_inventario(forzar_todo=False)

        self._correr_haskell_async(["delete", str(item_id)], al_eliminar)


if __name__ == "__main__":
    ventana_raiz = ctk.CTk()
    app = InventarioApp(ventana_raiz)
    ventana_raiz.mainloop()