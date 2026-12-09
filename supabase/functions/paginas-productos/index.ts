// Le pide a GitHub que rehaga las páginas de productos (/p/<id>/) apenas se guarda algo en el panel,
// en vez de esperar a la vuelta programada. La llama admin.html al guardar, borrar o importar productos.
//
// Secreto (Supabase → Edge Functions → Secrets):
//   GITHUB_PAGINAS_TOKEN  token "fine-grained" de GitHub, solo del repo lilen-tienda, con permiso Actions: Read and write
import { createClient } from "npm:@supabase/supabase-js@2.49.4";

const WORKFLOW = "https://api.github.com/repos/albocando19/lilen-tienda/actions/workflows/productos.yml/dispatches";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (b: unknown, s = 200) => new Response(JSON.stringify(b), { status: s, headers: { ...cors, "Content-Type": "application/json" } });

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  try {
    // Solo el equipo de la tienda
    const yo = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_ANON_KEY")!, {
      global: { headers: { Authorization: req.headers.get("Authorization") ?? "" } }, auth: { persistSession: false },
    });
    const { data: staff } = await yo.rpc("tienda_es_staff");
    if (!staff) return json({ ok: false, error: "No autorizado" }, 403);

    const token = Deno.env.get("GITHUB_PAGINAS_TOKEN");
    if (!token) return json({ ok: false, error: "Falta configurar GITHUB_PAGINAS_TOKEN" });

    // Si ya hay una vuelta corriendo, GitHub deja esta en espera y descarta las repetidas (concurrency del workflow)
    const r = await fetch(WORKFLOW, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "lilen-tienda" },
      body: JSON.stringify({ ref: "main" }),
    });
    if (r.status !== 204) return json({ ok: false, error: `GitHub respondió ${r.status}: ${(await r.text()).slice(0, 200)}` }, 502);
    return json({ ok: true });
  } catch (e) {
    return json({ ok: false, error: String((e as Error)?.message || e) }, 500);
  }
});
