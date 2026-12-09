// Avisa a Meta (Conversions API) las compras de la tienda recién cuando el pedido está pagado.
// La llama el panel (admin.html) al marcar un pedido como pagado y al abrir la pestaña Pedidos.
// Manda todos los pedidos pagados/enviados/entregados que todavía no se avisaron (de los últimos 7 días,
// que es lo que Meta acepta), así si una vez falla se recupera sola la próxima.
//
// Secretos (Supabase → Edge Functions → Secrets):
//   META_CAPI_TOKEN  token de la API de conversiones (Administrador de eventos → Configuración → Generar token)
//   META_TEST_CODE   opcional: código de "Probar eventos" para ver los eventos de prueba en Meta
import { createClient } from "npm:@supabase/supabase-js@2.49.4";

const PIXEL = "1520374060003633";
const GRAPH = "https://graph.facebook.com/v23.0";
const SITIO = "https://lilenmarquez.com.ar/";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (b: unknown, s = 200) => new Response(JSON.stringify(b), { status: s, headers: { ...cors, "Content-Type": "application/json" } });

// Meta pide los datos personales normalizados y con SHA-256
async function sha(v: string | null | undefined) {
  const s = (v ?? "").trim();
  if (!s) return undefined;
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
const norm = (v: string | null | undefined) =>
  (v ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
// Celular argentino -> 549 + 10 dígitos (igual que en el panel)
function telAR(n: string | null | undefined) {
  let d = String(n ?? "").replace(/\D/g, "");
  if (d.startsWith("00")) d = d.slice(2);
  if (d.startsWith("54")) d = d.slice(2);
  if (d.startsWith("9") && d.length === 11) d = d.slice(1);
  if (d.startsWith("0")) d = d.slice(1);
  if (d.length === 12) for (const k of [2, 3, 4]) if (d.substr(k, 2) === "15") { d = d.slice(0, k) + d.slice(k + 2); break; }
  return d.length === 10 ? "549" + d : null;
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  try {
    // Solo el equipo de la tienda
    const auth = req.headers.get("Authorization") ?? "";
    const yo = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_ANON_KEY")!, {
      global: { headers: { Authorization: auth } }, auth: { persistSession: false },
    });
    const { data: staff } = await yo.rpc("tienda_es_staff");
    if (!staff) return json({ ok: false, error: "No autorizado" }, 403);

    const token = Deno.env.get("META_CAPI_TOKEN");
    if (!token) return json({ ok: false, error: "Falta configurar META_CAPI_TOKEN" });

    const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
    const desde = new Date(Date.now() - 6.5 * 24 * 3600 * 1000).toISOString();
    const { data: peds, error } = await db.from("tienda_pedidos")
      .select("id, nombre, whatsapp, email, provincia, localidad, total, creado, cliente_id, meta_fbp, meta_fbc, meta_ua, tienda_pedido_items(cant, tienda_variantes(producto_id))")
      .in("estado", ["pagado", "enviado", "entregado"]).is("meta_compra", null).gte("creado", desde)
      .order("id").limit(200);
    if (error) throw error;
    if (!peds?.length) return json({ ok: true, enviados: 0 });

    const ahora = Math.floor(Date.now() / 1000);
    const eventos = await Promise.all(peds.map(async (p) => {
      const partes = norm(p.nombre) ? p.nombre.trim().split(/\s+/) : [];
      const ids = [...new Set(p.tienda_pedido_items.map((i: any) => i.tienda_variantes?.producto_id).filter(Boolean).map(String))];
      const tel = telAR(p.whatsapp);
      const user_data: Record<string, unknown> = {
        em: p.email ? [await sha(p.email.toLowerCase())] : undefined,
        ph: tel ? [await sha(tel)] : undefined,
        fn: partes[0] ? [await sha(norm(partes[0]))] : undefined,
        ln: partes.length > 1 ? [await sha(norm(partes.slice(1).join("")))] : undefined,
        ct: p.localidad ? [await sha(norm(p.localidad))] : undefined,
        st: p.provincia ? [await sha(norm(p.provincia))] : undefined,
        country: [await sha("ar")],
        external_id: p.cliente_id ? [await sha(p.cliente_id)] : undefined,
        fbp: p.meta_fbp || undefined,
        fbc: p.meta_fbc || undefined,
        client_user_agent: p.meta_ua || undefined,
      };
      return {
        event_name: "Purchase",
        event_time: ahora,
        event_id: "pedido-" + p.id, // mismo id que usaba el navegador: Meta no la cuenta dos veces
        // "website" exige el navegador de la clienta; si no lo tenemos (pedidos viejos) va como "other"
        action_source: p.meta_ua ? "website" : "other",
        event_source_url: SITIO,
        user_data,
        custom_data: {
          currency: "ARS", value: Number(p.total) || 0, content_type: "product", content_ids: ids,
          num_items: p.tienda_pedido_items.reduce((t: number, i: any) => t + (i.cant || 0), 0), order_id: String(p.id),
        },
      };
    }));

    const body: Record<string, unknown> = { data: eventos };
    const test = Deno.env.get("META_TEST_CODE");
    if (test) body.test_event_code = test;
    const r = await fetch(`${GRAPH}/${PIXEL}/events?access_token=${encodeURIComponent(token)}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const res = await r.json().catch(() => ({}));
    if (!r.ok) return json({ ok: false, error: res?.error?.message || "Meta respondió " + r.status }, 502);

    const marca = (test ? "prueba " : "enviada ") + new Date().toISOString();
    // Los de prueba no se marcan: así cuando se saque el código de prueba se mandan de verdad
    if (!test) await db.from("tienda_pedidos").update({ meta_compra: marca }).in("id", peds.map((p) => p.id));
    return json({ ok: true, enviados: peds.length, prueba: !!test, meta: res });
  } catch (e) {
    return json({ ok: false, error: String((e as Error)?.message || e) }, 500);
  }
});
