"""Genera una página por producto en /p/<id>/ para que al compartir el link (WhatsApp, Instagram, Facebook)
se vea la foto, el nombre y el precio, y para que Google encuentre cada producto. También rehace sitemap.xml.

La página tiene la información a la vista (para WhatsApp, Meta y Google) y a las personas las lleva
enseguida a la tienda con el producto abierto (/?p=<id>).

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


def pagina(p, foto, tam):
    pid = p["id"]
    minimo, varia, talles, colores, hay = resumen(p)
    precio = ("Desde " if varia else "") + plata(minimo)
    url = f"{SITIO}/p/{pid}/"
    tienda = f"/?p={pid}"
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
                   "seller": {"@type": "Organization", "name": "Lilén Márquez Indumentaria"}},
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
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title>
<meta name="description" content="{e(descripcion)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="product">
<meta property="og:site_name" content="Lilén Márquez Indumentaria">
<meta property="og:locale" content="es_AR">
<meta property="og:title" content="{e(p['nombre'])} · {e(precio)}">
<meta property="og:description" content="{e(descripcion)}">
<meta property="og:url" content="{url}">
{og_img}<meta property="product:price:amount" content="{round(minimo)}">
<meta property="product:price:currency" content="ARS">
<meta property="product:availability" content="{'in stock' if hay else 'out of stock'}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#FFF8F9">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<script>location.replace({json.dumps(tienda)});</script>
<style>
body{{margin:0;background:#FFF8F9;color:#2A1621;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:480px;margin:0 auto;padding:24px 16px;text-align:center}}
img{{width:100%;border-radius:6px;background:#F7DCE3}}
h1{{font:italic 400 30px/1.1 Georgia,serif;margin:18px 0 6px}}
.precio{{font-size:20px;font-weight:600}}
.hint{{color:#7C6470}}
a.btn{{display:inline-block;margin-top:18px;background:#B0275F;color:#fff;text-decoration:none;padding:14px 28px;border-radius:26px}}
</style>
</head>
<body>
<main>
{f'<img src="foto.jpg" alt="{e(p["nombre"])}" width="{tam[0]}" height="{tam[1]}">' if foto else ''}
<p class="hint">{e(p.get('categoria') or 'Lilén Márquez')}</p>
<h1>{e(p['nombre'])}</h1>
<p class="precio">{e(precio)}</p>
{f'<p class="hint">Talles: {e(", ".join(talles))}</p>' if talles else ''}{f'<p class="hint">Colores: {e(", ".join(colores))}</p>' if colores else ''}
{f'<p>{e(desc_extra)}</p>' if desc_extra else ''}
<a class="btn" href="{e(tienda)}">Ver talles y comprar</a>
<p class="hint"><a href="/">Lilén Márquez Indumentaria</a> · Envíos a todo el país</p>
</main>
</body>
</html>
"""


def main():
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
        cambios += escribir(os.path.join(CARPETA, pid, "index.html"), pagina(p, bool(tam), tam))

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
