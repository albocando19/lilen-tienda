"""Genera una página por producto en /p/<id>/ para que al compartir el link (WhatsApp, Instagram, Facebook)
se vea la foto, el nombre y el precio, y para que Google encuentre cada producto. También rehace sitemap.xml.

Cada página es la tienda misma (una copia de index.html) con el título, los datos para compartir y para Google
de esa prenda, y la prenda abierta. No redirige a ningún lado: así Google la toma como una página propia.
Por eso hay que volver a correrlo cuando cambia index.html (el workflow lo hace solo).

Lo corre solo GitHub (.github/workflows/productos.yml) cada media hora. Para probarlo a mano:
    python scripts/generar_productos.py
Necesita Pillow (pip install pillow) para pasar la foto a JPG, que es el formato que muestran todas las apps.
"""
import html
import io
import json
import os
import re
import shutil
import sys
import urllib.request

SUPABASE_URL = "https://jqqtjygmdoadofarnbco.supabase.co"
# Clave pública (la misma que usa la tienda): solo ve productos visibles
SUPABASE_KEY = "sb_publishable_5fSvvUgb3kU5zIxmQFWJHg_CKP508Do"
SITIO = "https://lilenmarquez.com.ar"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA = os.path.join(RAIZ, "p")
FOTOS_JSON = os.path.join(CARPETA, "fotos.json")  # qué foto se usó para cada producto (para no bajarla de nuevo)
ANCHO_FOTO = 1080


def api(ruta):
    req = urllib.request.Request(f"{SUPABASE_URL}/rest/v1/{ruta}", headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def plata(n):
    return "$" + f"{round(float(n)):,}".replace(",", ".")


def escribir(ruta, contenido):
    """Escribe solo si cambió, así las corridas sin cambios no generan commits."""
    try:
        with open(ruta, encoding="utf-8") as f:
            if f.read() == contenido:
                return False
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="\n") as f:
        f.write(contenido)
    return True


def foto_jpg(url, destino):
    from PIL import Image  # solo hace falta cuando hay fotos nuevas
    with urllib.request.urlopen(url, timeout=60) as r:
        img = Image.open(io.BytesIO(r.read()))
        img.load()
    if img.mode != "RGB":
        fondo = Image.new("RGB", img.size, (255, 248, 249))
        fondo.paste(img, mask=img.getchannel("A") if "A" in img.getbands() else None)
        img = fondo
    if img.width > ANCHO_FOTO:
        img = img.resize((ANCHO_FOTO, round(img.height * ANCHO_FOTO / img.width)), Image.LANCZOS)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    img.save(destino, "JPEG", quality=82, optimize=True, progressive=True)
    return img.width, img.height


def resumen(p):
    """Precio a mostrar y opciones con stock (talles, colores)."""
    vs = [v for v in p.get("tienda_variantes") or [] if v.get("activo", True)]
    con = [v for v in vs if (v.get("stock") or 0) > 0]
    precios = [float(v["precio"] if v.get("precio") is not None else p["precio"]) for v in con] or [float(p["precio"])]
    minimo, varia = min(precios), max(precios) != min(precios)
    talles, colores = [], []
    for v in con:
        t, c = (v.get("talle") or "").strip(), (v.get("color") or "").strip()
        if t and not re.fullmatch(r"[úu]nico", t, re.I) and t not in talles:
            talles.append(t)
        if c and c not in colores:
            colores.append(c)
    return minimo, varia, talles, colores, bool(con)


def envio_y_devolucion(costo_envio):
    """Datos que Google pide en cada producto (envío y política de devolución) para mostrarlo en Shopping."""
    dias = lambda a, b: {"@type": "QuantitativeValue", "minValue": a, "maxValue": b, "unitCode": "DAY"}
    envio = {
        "@type": "OfferShippingDetails",
        "shippingRate": {"@type": "MonetaryAmount", "value": round(float(costo_envio)), "currency": "ARS"},
        "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "AR"},
        "deliveryTime": {"@type": "ShippingDeliveryTime",
                         "handlingTime": dias(4, 7),   # "Armamos tu pedido en 4 a 7 días hábiles"
                         "transitTime": dias(2, 7)},   # Correo Argentino a sucursal
    }
    # Botón de arrepentimiento (Ley 24.240): 10 días, por correo y sin costo para la clienta
    devolucion = {
        "@type": "MerchantReturnPolicy", "applicableCountry": "AR",
        "returnPolicyCategory": "https://schema.org/MerchantReturnFiniteReturnWindow", "merchantReturnDays": 10,
        "returnMethod": "https://schema.org/ReturnByMail", "returnFees": "https://schema.org/FreeReturn",
        "merchantReturnLink": f"{SITIO}/#arrepentimiento",
    }
    return envio, devolucion


ENVIO = DEVOLUCION = None


def pagina(p, foto, tam, todos=()):
    pid = p["id"]
    minimo, varia, talles, colores, hay = resumen(p)
    precio = ("Desde " if varia else "") + plata(minimo)
    url = f"{SITIO}/p/{pid}/"
    tienda = f"/p/{pid}/"
    titulo = f"{p['nombre']} | Lilén Márquez"
    partes = [precio]
    if talles:
        partes.append("Talles " + ", ".join(talles))
    if colores:
        partes.append(", ".join(colores))
    if not hay:
        partes.append("Sin stock por ahora")
    desc_extra = re.sub(r"\s+", " ", p.get("descripcion") or "").strip()
    descripcion = " · ".join(partes) + (". " + desc_extra if desc_extra else ". Envíos a todo el país.")
    if len(descripcion) > 200:
        descripcion = descripcion[:197].rsplit(" ", 1)[0] + "…"
    e = lambda s: html.escape(str(s), quote=True)
    ld = {
        "@context": "https://schema.org", "@type": "Product", "name": p["nombre"], "url": url,
        "image": [f"{SITIO}/p/{pid}/foto.jpg"] + (p.get("fotos") or [])[1:4] if foto else (p.get("fotos") or [])[:4],
        "description": desc_extra or p["nombre"], "brand": {"@type": "Brand", "name": "Lilén Márquez"},
        "offers": {"@type": "Offer", "priceCurrency": "ARS", "price": round(minimo), "url": url,
                   "availability": "https://schema.org/InStock" if hay else "https://schema.org/OutOfStock",
                   "seller": {"@type": "Organization", "name": "Lilén Márquez Indumentaria"},
                   "shippingDetails": ENVIO, "hasMerchantReturnPolicy": DEVOLUCION},
    }
    if p.get("categoria"):
        ld["category"] = p["categoria"]
    og_img = ""
    if foto:
        og_img = (f'<meta property="og:image" content="{SITIO}/p/{pid}/foto.jpg">\n'
                  f'<meta property="og:image:type" content="image/jpeg">\n'
                  f'<meta property="og:image:width" content="{tam[0]}">\n<meta property="og:image:height" content="{tam[1]}">\n'
                  f'<meta property="og:image:alt" content="{e(p["nombre"])}">\n'
                  f'<meta name="twitter:image" content="{SITIO}/p/{pid}/foto.jpg">\n')
    ld_json = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")  # que una descripción no pueda cerrar el <script>
    cabeza = (f'<title>{e(titulo)}</title>\n'
              f'<meta name="description" content="{e(descripcion)}">\n'
              f'<link rel="canonical" href="{url}">\n'
              f'<meta property="og:type" content="product">\n'
              f'<meta property="og:site_name" content="Lilén Márquez Indumentaria">\n'
              f'<meta property="og:title" content="{e(p["nombre"])} · {e(precio)}">\n'
              f'<meta property="og:description" content="{e(descripcion)}">\n'
              f'<meta property="og:url" content="{url}">\n'
              f'<meta property="og:locale" content="es_AR">\n'
              f'{og_img}<meta property="product:price:amount" content="{round(minimo)}">\n'
              f'<meta property="product:price:currency" content="ARS">\n'
              f'<meta property="product:availability" content="{"in stock" if hay else "out of stock"}">\n'
              f'<meta name="twitter:card" content="summary_large_image">\n'
              f'<script type="application/ld+json" id="ldProd">{ld_json}</script>\n'
              f'<script>window.PRODUCTO_INICIAL = {pid};</script>')
    # Lo que se ve antes de que cargue la tienda (y lo que leen los buscadores que no ejecutan JavaScript)
    tarjeta = (f'<div class="grid" id="grid"><a class="prod" href="{e(tienda)}">'
               + (f'<div class="ph"><img src="foto.jpg" alt="{e(p["nombre"])}" width="{tam[0]}" height="{tam[1]}"></div>' if foto else '')
               + f'<h3>{e(p["nombre"])}</h3><div class="precio">{e(precio)}</div>'
               + (f'<p class="hint">Talles: {e(", ".join(talles))}</p>' if talles else '')
               + (f'<p class="hint">Colores: {e(", ".join(colores))}</p>' if colores else '')
               + (f'<p class="desc">{e(desc_extra)}</p>' if desc_extra else '')
               + '</a></div>')
    return armar_desde_tienda(cabeza, tarjeta, ficha(p, foto, tam, precio, talles, colores, desc_extra, hay, todos))


def ficha(p, foto, tam, precio, talles, colores, desc, hay, todos):
    """Lo primero que ve Google (y la clienta al cerrar la prenda): la ficha de esa prenda con su propio <h1>,
    en lugar del cartel grande de la tienda. Así cada página es única y no una copia de la home.
    Abajo, links a otras prendas de la misma categoría para que Google las encuentre más rápido."""
    e = lambda s: html.escape(str(s), quote=True)
    pid, cat = p["id"], (p.get("categoria") or "").strip()
    parecidos = [x for x in todos if x["id"] != pid and cat and (x.get("categoria") or "").strip() == cat]
    if len(parecidos) < 8:
        parecidos += [x for x in todos if x["id"] != pid and x not in parecidos][: 8 - len(parecidos)]
    # rotamos según el id para que no todas las páginas linkeen a las mismas prendas
    if parecidos:
        k = pid % len(parecidos)
        parecidos = (parecidos[k:] + parecidos[:k])[:8]
    links = "".join(f'<li><a href="/p/{x["id"]}/">{e(x["nombre"])}</a></li>' for x in parecidos)
    miga = f'<a href="/">Inicio</a>' + (f' › <span>{e(cat)}</span>' if cat else '')
    return (
        '<section class="ficha wrap" id="ficha">\n'
        '<style>.ficha{padding-top:24px;padding-bottom:28px}.ficha .miga{font-size:13px;color:var(--muted);margin:0 0 14px}'
        '.ficha .miga a{color:inherit}.ficha .f-grid{display:grid;gap:22px}'
        '@media(min-width:760px){.ficha .f-grid{grid-template-columns:minmax(0,420px) 1fr;gap:40px;align-items:start}}'
        '.ficha .f-foto img{width:100%;height:auto;border-radius:18px;display:block;background:var(--card)}'
        '.ficha h1{margin:0 0 8px;font:italic 400 clamp(34px,6vw,58px)/1 var(--display);letter-spacing:-.02em}'
        '.ficha .f-precio{font-size:24px;font-weight:600;margin:0 0 14px}.ficha .f-dato{margin:0 0 6px;color:var(--muted)}'
        '.ficha .f-desc{margin:14px 0 18px;white-space:pre-line}.ficha .f-mas{margin-top:26px}'
        '.ficha .f-mas h2{font-size:15px;font-weight:600;margin:0 0 8px}.ficha .f-mas ul{margin:0;padding-left:18px;columns:2;column-gap:24px}'
        '.ficha .f-mas li{margin:0 0 4px}.ficha .f-mas a{color:var(--ink)}</style>\n'
        f'<p class="miga">{miga}</p>\n<div class="f-grid">\n'
        + (f'<div class="f-foto"><img src="/p/{pid}/foto.jpg" alt="{e(p["nombre"])}" width="{tam[0]}" height="{tam[1]}"></div>\n' if foto else '')
        + '<div class="f-info">\n'
        f'<h1>{e(p["nombre"])}</h1>\n<p class="f-precio">{e(precio)}</p>\n'
        + (f'<p class="f-dato">Talles: {e(", ".join(talles))}</p>\n' if talles else '')
        + (f'<p class="f-dato">Colores: {e(", ".join(colores))}</p>\n' if colores else '')
        + ('' if hay else '<p class="f-dato">Sin stock por ahora</p>\n')
        + (f'<p class="f-desc">{e(desc)}</p>\n' if desc else '<p class="f-desc">Envíos a todo el país.</p>\n')
        + f'<a class="btn-ver" href="/p/{pid}/" onclick="event.preventDefault();verProducto({pid})">Elegir talle y comprar</a>\n'
        + (f'<nav class="f-mas" aria-label="Más prendas"><h2>{"Más de " + e(cat) if cat else "Más prendas"}</h2><ul>{links}</ul></nav>\n' if links else '')
        + '</div>\n</div>\n'
        '<div id="arcos" hidden></div>\n'   # la tienda pinta fotos ahí; en la ficha no se muestra
        '</section>')


# La página de cada prenda es la tienda misma (index.html) con su propio título, datos para compartir y para Google,
# y la prenda abierta: así no hay redirección y Google ve una página por prenda con su dirección.
_PLANTILLA = None
_HEAD_TIENDA = re.compile(r"<title>.*?</title>.*?<meta property=\"og:locale\" content=\"es_AR\">\n", re.S)
_GRILLA = '<div class="grid" id="grid"><div class="vacio">Cargando productos…</div></div>'
_HERO = re.compile(r'<section class="hero wrap">.*?</section>', re.S)


def armar_desde_tienda(cabeza, tarjeta, ficha_html=None):
    global _PLANTILLA
    if _PLANTILLA is None:
        with open(os.path.join(RAIZ, "index.html"), encoding="utf-8") as f:
            _PLANTILLA = f.read()
        if len(_HEAD_TIENDA.findall(_PLANTILLA)) != 1 or _PLANTILLA.count(_GRILLA) != 1 or len(_HERO.findall(_PLANTILLA)) != 1:
            sys.exit("index.html cambió y no encuentro dónde poner los datos de la prenda: revisar generar_productos.py")
    pagina = _HEAD_TIENDA.sub(lambda m: cabeza + "\n", _PLANTILLA, count=1)
    if ficha_html:
        pagina = _HERO.sub(lambda m: ficha_html, pagina, count=1)
    return pagina.replace(_GRILLA, tarjeta, 1)


def main():
    global ENVIO, DEVOLUCION
    config = api("tienda_config?select=costo_envio&limit=1")
    ENVIO, DEVOLUCION = envio_y_devolucion((config[0].get("costo_envio") if config else None) or 15000)
    productos = api("tienda_productos?select=id,nombre,descripcion,categoria,precio,fotos,"
                    "tienda_variantes(talle,color,stock,precio,activo)&activo=eq.true&order=id")
    if not productos:
        sys.exit("La tienda no devolvió productos: no se toca nada (por las dudas).")
    try:
        with open(FOTOS_JSON, encoding="utf-8") as f:
            fotos_usadas = json.load(f)
    except FileNotFoundError:
        fotos_usadas = {}

    ids = set()
    cambios = 0
    for p in productos:
        pid = str(p["id"])
        ids.add(pid)
        destino = os.path.join(CARPETA, pid, "foto.jpg")
        url_foto = (p.get("fotos") or [None])[0]
        tam = None
        if url_foto:
            previa = fotos_usadas.get(pid)
            if previa and previa.get("url") == url_foto and os.path.exists(destino):
                tam = tuple(previa["tam"])
            else:
                try:
                    tam = foto_jpg(url_foto, destino)
                    fotos_usadas[pid] = {"url": url_foto, "tam": list(tam)}
                    cambios += 1
                except Exception as ex:  # una foto rota no frena al resto
                    print(f"Producto {pid}: no se pudo bajar la foto ({ex})")
        if not tam and os.path.exists(destino):
            os.remove(destino)
            fotos_usadas.pop(pid, None)
        cambios += escribir(os.path.join(CARPETA, pid, "index.html"), pagina(p, bool(tam), tam, productos))

    # Productos que ya no están visibles: se borra su página (el link igual lleva a la tienda por 404.html)
    for nombre in os.listdir(CARPETA) if os.path.isdir(CARPETA) else []:
        if nombre.isdigit() and nombre not in ids:
            shutil.rmtree(os.path.join(CARPETA, nombre))
            fotos_usadas.pop(nombre, None)
            cambios += 1

    escribir(FOTOS_JSON, json.dumps(dict(sorted(fotos_usadas.items(), key=lambda x: int(x[0]))), indent=0) + "\n")
    urls = [f"  <url><loc>{SITIO}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>"]
    urls += [f"  <url><loc>{SITIO}/p/{p['id']}/</loc><changefreq>weekly</changefreq><priority>0.7</priority></url>" for p in productos]
    escribir(os.path.join(RAIZ, "sitemap.xml"),
             '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n")
    print(f"{len(productos)} productos · {cambios} cambios")


if __name__ == "__main__":
    main()
