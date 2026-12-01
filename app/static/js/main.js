// Controle de Modais e Requisicoes Assincronas (Funcao C2: obter_ficha_tecnica_filme)

function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function aplicarFallbackPoster(img, titulo) {
    if (!img) return;
    img.onerror = null;
    const nome = titulo || img.alt || "Oscar Tracker";
    img.src = `data:image/svg+xml;charset=UTF-8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='500' height='750' viewBox='0 0 500 750'%3E%3Crect fill='%230f172a' width='500' height='750'/%3E%3Crect x='20' y='20' width='460' height='710' rx='16' fill='none' stroke='%23d4af37' stroke-width='2' stroke-opacity='0.4'/%3E%3Ctext fill='%23d4af37' font-family='system-ui, sans-serif' font-size='22' font-weight='bold' x='50%25' y='48%25' text-anchor='middle'%3E${encodeURIComponent(nome)}%3C/text%3E%3Ctext fill='%2394a3b8' font-family='system-ui, sans-serif' font-size='14' x='50%25' y='53%25' text-anchor='middle'%3EOscar Tracker%3C/text%3E%3C/svg%3E`;
}

async function abrirModal(tmdbId) {
    const modal = document.getElementById("movieModal");
    const content = document.getElementById("modalContent");

    modal.classList.remove("hidden");
    document.body.classList.add("overflow-hidden");

    content.innerHTML = `
        <div class="flex flex-col items-center justify-center py-20 text-slate-400">
            <i data-lucide="loader-2" class="w-10 h-10 animate-spin text-amber-400 mb-3"></i>
            <p class="text-sm">Carregando ficha técnica consolidada (REPEATABLE READ)...</p>
        </div>
    `;
    lucide.createIcons();

    try {
        const response = await fetch(`/api/filmes/${tmdbId}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const f = await response.json();

        const paisesStr = f.paises && f.paises.length > 0 ? ` · ${f.paises.map(escapeHtml).join(", ")}` : "";
        const statusBadge = f.status_derivado === "LANCADO"
            ? `<span class="bg-emerald-950/90 text-emerald-300 border border-emerald-500/40 text-[10px] font-bold uppercase px-2 py-0.5 rounded">Lançado</span>`
            : `<span class="bg-purple-950/90 text-purple-300 border border-purple-500/40 text-[10px] font-bold uppercase px-2 py-0.5 rounded">Estreia Futura</span>`;

        content.innerHTML = `
            <div class="space-y-6">
                <!-- Cabecalho: Poster + Titulo + Scores -->
                <div class="flex flex-col sm:flex-row gap-6">
                    <div class="w-full sm:w-44 aspect-[2/3] bg-slate-950 rounded-xl overflow-hidden flex-shrink-0 shadow-xl border border-slate-800">
                        ${f.poster_path
                            ? `<img src="https://image.tmdb.org/t/p/w500${escapeHtml(f.poster_path)}" alt="${escapeHtml(f.titulo)}" onerror="aplicarFallbackPoster(this)" class="w-full h-full object-cover">`
                            : `<div class="w-full h-full flex flex-col items-center justify-center text-slate-500 p-4 text-center"><i data-lucide="clapperboard" class="w-8 h-8 mb-2 text-amber-500/40"></i><span class="text-xs">Sem pôster</span></div>`}
                    </div>

                    <div class="flex-grow space-y-3">
                        <div class="flex items-start justify-between gap-4">
                            <div>
                                <div class="flex items-center gap-2 mb-1">
                                    <span class="text-xs uppercase tracking-wider text-amber-400 font-mono font-semibold">Oscar ${escapeHtml(f.ano_edicao)}</span>
                                    ${statusBadge}
                                </div>
                                <h2 class="text-2xl font-black text-white leading-tight">${escapeHtml(f.titulo)}</h2>
                                <p class="text-xs text-slate-400 italic">${escapeHtml(f.titulo_original)} · ${f.duracao_min ? escapeHtml(f.duracao_min) + " min" : "Duração N/A"}${paisesStr}</p>
                                <p class="text-[11px] text-slate-500 mt-0.5 font-mono">Estreia comercial (EUA): ${escapeHtml(f.release_date)}</p>
                            </div>
                            <div class="text-right flex-shrink-0 bg-slate-950/80 border border-amber-500/30 p-2.5 rounded-xl">
                                <span class="block text-2xl font-black text-amber-400 font-mono">${Number(f.oscar_buzz_score).toFixed(1)}</span>
                                <span class="text-[10px] uppercase tracking-widest text-slate-500 font-bold">Buzz Score</span>
                            </div>
                        </div>

                        <!-- Metricas Criticas -->
                        <div class="grid grid-cols-3 gap-2 pt-1">
                            <div class="bg-slate-950 border border-slate-800/80 p-2 rounded-lg text-center">
                                <span class="block text-[10px] uppercase text-slate-500 font-bold">IMDb Rating</span>
                                <span class="text-sm font-black text-yellow-400 font-mono">${f.imdb_rating !== null && f.imdb_rating !== undefined ? escapeHtml(f.imdb_rating) + " / 10" : "N/A"}</span>
                            </div>
                            <div class="bg-slate-950 border border-slate-800/80 p-2 rounded-lg text-center">
                                <span class="block text-[10px] uppercase text-slate-500 font-bold">Metascore</span>
                                <span class="text-sm font-black text-emerald-400 font-mono">${f.metascore !== null && f.metascore !== undefined ? escapeHtml(f.metascore) + " / 100" : "N/A"}</span>
                            </div>
                            <div class="bg-slate-950 border border-slate-800/80 p-2 rounded-lg text-center">
                                <span class="block text-[10px] uppercase text-slate-500 font-bold">Popularidade</span>
                                <span class="text-sm font-black text-blue-400 font-mono">${Number(f.popularidade).toFixed(1)}</span>
                            </div>
                        </div>

                        <!-- Generos -->
                        <div class="flex flex-wrap gap-1.5 pt-1">
                            ${(f.generos || []).map(g => `<span class="text-xs bg-slate-800 text-slate-300 px-2.5 py-0.5 rounded-md font-medium">${escapeHtml(g.nome)}</span>`).join("")}
                        </div>
                    </div>
                </div>

                <!-- Premios Preliminares (OMDb - RN7) -->
                ${f.premios_texto ? `
                    <div class="bg-amber-500/5 border border-amber-500/20 rounded-xl p-3 flex items-start space-x-2.5">
                        <i data-lucide="sparkles" class="w-4 h-4 text-amber-400 flex-shrink-0 mt-0.5"></i>
                        <div class="text-xs">
                            <span class="font-bold uppercase tracking-wider text-amber-300 font-mono block mb-0.5">Prêmios Preliminares (OMDb)</span>
                            <p class="text-slate-300">${escapeHtml(f.premios_texto)}</p>
                        </div>
                    </div>
                ` : ""}

                <!-- Sinopse -->
                <div class="space-y-1">
                    <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 font-mono">Sinopse</h4>
                    <p class="text-sm text-slate-300 leading-relaxed">${escapeHtml(f.sinopse || "Sinopse não informada.")}</p>
                </div>

                <!-- Onde Assistir no Brasil (Disponibilidade + Atribuicao TMDB/JustWatch - Secao 1.2) -->
                <div class="space-y-2 pt-2 border-t border-slate-800">
                    <div class="flex flex-wrap items-center justify-between gap-2">
                        <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 font-mono">Onde Assistir no Brasil (Oferta Atual)</h4>
                        <div class="flex items-center space-x-2 text-[10px]">
                            <span class="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 font-bold text-cyan-400 tracking-wider">TMDB</span>
                            <span class="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 font-bold text-amber-400">JustWatch</span>
                        </div>
                    </div>
                    ${f.streamings && f.streamings.length > 0 ? `
                        <div class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2">
                            ${f.streamings.map(st => `
                                <div class="bg-slate-950 border border-slate-800/90 p-2.5 rounded-lg flex items-center justify-between gap-2">
                                    <div class="min-w-0">
                                        <p class="text-xs font-bold text-white truncate">${escapeHtml(st.nome)}</p>
                                        <span class="text-[10px] text-amber-400 font-semibold uppercase tracking-wider block">${escapeHtml(st.modalidade)}</span>
                                        ${st.data_coleta ? `<span class="text-[9px] text-slate-500 font-mono">Coleta: ${escapeHtml(st.data_coleta)}</span>` : ""}
                                    </div>
                                    <span class="text-[10px] bg-slate-800 text-slate-300 font-mono px-2 py-0.5 rounded border border-slate-700 flex-shrink-0">BR</span>
                                </div>
                            `).join("")}
                        </div>
                    ` : `<p class="text-xs text-slate-500 italic">Nenhuma plataforma de streaming identificada no Brasil no momento (em cartaz nos cinemas ou estreia futura).</p>`}
                </div>

                <!-- Candidaturas ao Oscar -->
                ${f.candidaturas && f.candidaturas.length > 0 ? `
                    <div class="space-y-2 pt-2 border-t border-slate-800">
                        <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 font-mono">Candidaturas da Temporada</h4>
                        <div class="flex flex-wrap gap-2">
                            ${f.candidaturas.map(c => `
                                <span class="text-xs bg-slate-950 border ${c.status === "VENCEDOR" ? "border-amber-500/60 text-amber-300" : (c.status === "INDICADO" ? "border-blue-500/50 text-blue-300" : "border-slate-700 text-slate-400")} px-3 py-1.5 rounded-lg flex items-center space-x-1.5 font-medium">
                                    <i data-lucide="${c.status === "VENCEDOR" ? "trophy" : (c.status === "INDICADO" ? "award" : "sparkles")}" class="w-3.5 h-3.5"></i>
                                    <span>${escapeHtml(c.categoria_nome)}${c.profissional_nome ? " — " + escapeHtml(c.profissional_nome) : ""}</span>
                                    <strong class="uppercase text-[10px] ml-1">(${escapeHtml(c.status)})</strong>
                                </span>
                            `).join("")}
                        </div>
                    </div>
                ` : ""}

                <!-- Elenco (Top 10 completo) & Equipe Chave -->
                <div class="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-slate-800">
                    <div>
                        <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 font-mono mb-2">Equipe Chave</h4>
                        <ul class="text-xs space-y-1 text-slate-300">
                            ${(f.equipe || []).length > 0
                                ? f.equipe.map(eq => `<li><span class="text-slate-500 uppercase">${escapeHtml(eq.funcao)}:</span> <strong class="text-white">${escapeHtml(eq.nome)}</strong></li>`).join("")
                                : `<li class="text-slate-500 italic">Sem créditos técnicos registrados.</li>`}
                        </ul>
                    </div>

                    <div>
                        <h4 class="text-xs font-bold uppercase tracking-wider text-slate-400 font-mono mb-2">Elenco Principal (Top 10)</h4>
                        <ul class="text-xs space-y-1 text-slate-300">
                            ${(f.elenco || []).length > 0
                                ? f.elenco.slice(0, 10).map(at => `<li><strong class="text-white">${escapeHtml(at.nome)}</strong> <span class="text-slate-500">como ${escapeHtml(at.character_name || "Não informado")}</span></li>`).join("")
                                : `<li class="text-slate-500 italic">Sem elenco registrado.</li>`}
                        </ul>
                    </div>
                </div>

            </div>
        `;
        lucide.createIcons();

    } catch (err) {
        content.innerHTML = `
            <div class="p-8 text-center space-y-3">
                <i data-lucide="alert-triangle" class="w-10 h-10 text-red-400 mx-auto"></i>
                <p class="text-sm text-red-300">Não foi possível carregar os detalhes do filme (${escapeHtml(err.message)}).</p>
                <button onclick="fecharModal()" class="px-4 py-2 bg-slate-800 text-xs rounded-lg text-white">Fechar</button>
            </div>
        `;
        lucide.createIcons();
    }
}

function fecharModal() {
    const modal = document.getElementById("movieModal");
    modal.classList.add("hidden");
    document.body.classList.remove("overflow-hidden");
}

// Fechar modal ao clicar fora ou pressionar ESC
window.addEventListener("click", (e) => {
    const modal = document.getElementById("movieModal");
    if (e.target === modal) {
        fecharModal();
    }
});

window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
        fecharModal();
    }
});
