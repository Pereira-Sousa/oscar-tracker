"""
Script Unificado de Execucao de Cargas e Populacao do Banco de Dados (Etapa 3: A3, A5, A6, A7).

Modos de execucao:
  1. Modo --live (padrao): consome as APIs publicas da TMDB e da OMDb usando as chaves do .env,
     na ordem A3 -> A5 -> A6 -> A7, com advisory lock no PostgreSQL, transacao por filme,
     checkpoint e fila de quarentena.
  2. Modo --demo: popula amostra offline coerente com todas as RNs (edicoes 2024, 2025 e 2027,
     incluindo estreias LANCADAS e FUTURAS) para testes rapidos sem chaves de API.
"""
import argparse
import os
import sys
from typing import Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config import settings
from app.database import get_connection, get_db_cursor
from scripts.buzz_score import calcular_oscar_buzz_score
from scripts.carga_omdb import atualizar_avaliacoes_criticas
from scripts.carga_tmdb import (
    atualizar_catalogo_streaming,
    carregar_plataformas_tmdb,
    sincronizar_filmes_temporada,
)
from scripts.controle_carga import adquirir_trava_carga

AMOSTRA_FILMES_DEMO = [
    # ========================================================================
    # EDICAO 2025 (Janela: 2024-01-01 a 2024-12-31 | Cerimonia: 2025-03-02)
    # ========================================================================
    {
        "ano_edicao": 2025,
        "tmdb_id": 693134,
        "imdb_id": "tt15239678",
        "titulo": "Duna: Parte 2",
        "titulo_original": "Dune: Part Two",
        "sinopse": "Paul Atreides se une a Chani e aos Fremen em busca de vingança contra os conspiradores que destruíram sua família.",
        "poster_path": "/8b8R8l88Qje9dn9OE8PY05Nxl1X.jpg",
        "release_date": "2024-03-01",
        "duracao_min": 166,
        "popularidade": 285.5,
        "imdb_rating": 8.5,
        "metascore": 79,
        "premios_texto": "Won 2 Oscars. Another 85 wins & 120 nominations.",
        "paises": ["US", "CA"],
        "generos": ["Ficção científica", "Aventura", "Drama"],
        "streamings": [
            {"provider_id": 1899, "nome": "Max", "modalidade": "ASSINATURA", "logo": "/fksCUZ9QDWZMUwL2Lg3voCKfl8.jpg"},
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
            {"provider_id": 3, "nome": "Google Play", "modalidade": "COMPRA", "logo": "/tbEdFQDwx5LEVr8Wp68X09DTUm1.jpg"},
        ],
        "elenco": [
            {"person_id": 1190668, "nome": "Timothée Chalamet", "char": "Paul Atreides", "ordem": 1},
            {"person_id": 505710, "nome": "Zendaya", "char": "Chani", "ordem": 2},
            {"person_id": 1373737, "nome": "Florence Pugh", "char": "Princesa Irulan", "ordem": 3},
            {"person_id": 932967, "nome": "Austin Butler", "char": "Feyd-Rautha", "ordem": 4},
        ],
        "equipe": [
            {"person_id": 137427, "nome": "Denis Villeneuve", "funcao": "DIRETOR"},
            {"person_id": 137427, "nome": "Denis Villeneuve", "funcao": "ROTEIRISTA"},
            {"person_id": 947, "nome": "Hans Zimmer", "funcao": "COMPOSITOR"},
            {"person_id": 60515, "nome": "Greig Fraser", "funcao": "DIRETOR_FOTOGRAFIA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "INDICADO"},
            {"categoria": "Melhor Som", "status": "VENCEDOR"},
            {"categoria": "Melhores Efeitos Visuais", "status": "VENCEDOR"},
            {"categoria": "Melhor Fotografia", "status": "INDICADO", "person_id": 60515},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 1064213,
        "imdb_id": "tt27054320",
        "titulo": "Anora",
        "titulo_original": "Anora",
        "sinopse": "Anora, uma jovem profissional do sexo do Brooklyn, conhece e se casa por impulso com o filho de um influente oligarca russo.",
        "poster_path": "/cgXk2tNYhJZLXdBDO5DidAVzQ82.jpg",
        "release_date": "2024-10-18",
        "duracao_min": 139,
        "popularidade": 210.0,
        "imdb_rating": 8.0,
        "metascore": 91,
        "premios_texto": "Won 5 Oscars. Another 48 wins & 75 nominations.",
        "paises": ["US"],
        "generos": ["Comédia", "Drama", "Romance"],
        "streamings": [
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
            {"provider_id": 3, "nome": "Google Play", "modalidade": "ALUGUEL", "logo": "/tbEdFQDwx5LEVr8Wp68X09DTUm1.jpg"},
        ],
        "elenco": [
            {"person_id": 2043681, "nome": "Mikey Madison", "char": "Anora", "ordem": 1},
            {"person_id": 2577607, "nome": "Mark Eydelshteyn", "char": "Ivan", "ordem": 2},
            {"person_id": 1493414, "nome": "Yura Borisov", "char": "Igor", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 64673, "nome": "Sean Baker", "funcao": "DIRETOR"},
            {"person_id": 64673, "nome": "Sean Baker", "funcao": "ROTEIRISTA"},
            {"person_id": 64673, "nome": "Sean Baker", "funcao": "MONTADOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "VENCEDOR"},
            {"categoria": "Melhor Direção", "status": "VENCEDOR", "person_id": 64673},
            {"categoria": "Melhor Atriz", "status": "VENCEDOR", "person_id": 2043681},
            {"categoria": "Melhor Ator Coadjuvante", "status": "INDICADO", "person_id": 1493414},
            {"categoria": "Melhor Roteiro Original", "status": "VENCEDOR", "person_id": 64673},
            {"categoria": "Melhor Montagem", "status": "VENCEDOR", "person_id": 64673},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 974576,
        "imdb_id": "tt20215234",
        "titulo": "Conclave",
        "titulo_original": "Conclave",
        "sinopse": "Após a morte inesperada do Papa, o Cardeal Lawrence é encarregado de liderar um dos processos mais secretos do mundo: a eleição do novo pontífice.",
        "poster_path": "/m5x8D0bZ3eKqIVWZ5y7TnZ2oTVg.jpg",
        "release_date": "2024-10-25",
        "duracao_min": 120,
        "popularidade": 178.0,
        "imdb_rating": 7.8,
        "metascore": 79,
        "premios_texto": "Won 1 Oscar. Another 22 wins & 64 nominations.",
        "paises": ["GB", "US"],
        "generos": ["Drama", "Mistério", "Thriller"],
        "streamings": [
            {"provider_id": 119, "nome": "Prime Video", "modalidade": "ASSINATURA", "logo": "/emthp39XA2zahYni5Yj810ehkn7.jpg"},
        ],
        "elenco": [
            {"person_id": 5469, "nome": "Ralph Fiennes", "char": "Cardeal Thomas Lawrence", "ordem": 1},
            {"person_id": 8784, "nome": "Stanley Tucci", "char": "Cardeal Bellini", "ordem": 2},
            {"person_id": 388, "nome": "John Lithgow", "char": "Cardeal Tremblay", "ordem": 3},
            {"person_id": 1269, "nome": "Isabella Rossellini", "char": "Irmã Agnes", "ordem": 4},
        ],
        "equipe": [
            {"person_id": 90708, "nome": "Edward Berger", "funcao": "DIRETOR"},
            {"person_id": 1279, "nome": "Peter Straughan", "funcao": "ROTEIRISTA"},
            {"person_id": 1083989, "nome": "Volker Bertelmann", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "INDICADO"},
            {"categoria": "Melhor Ator", "status": "INDICADO", "person_id": 5469},
            {"categoria": "Melhor Atriz Coadjuvante", "status": "INDICADO", "person_id": 1269},
            {"categoria": "Melhor Roteiro Adaptado", "status": "VENCEDOR", "person_id": 1279},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 845781,
        "imdb_id": "tt28259169",
        "titulo": "O Brutalista",
        "titulo_original": "The Brutalist",
        "sinopse": "Trinta anos na vida de László Tóth, um arquiteto judeu que sobrevive ao Holocausto e migra para os Estados Unidos para reconstruir sua arte e carreira.",
        "poster_path": "/vP7Yd6couiAaw9jgMd5cjMRj3hQ.jpg",
        "release_date": "2024-12-20",
        "duracao_min": 215,
        "popularidade": 165.0,
        "imdb_rating": 8.1,
        "metascore": 88,
        "premios_texto": "Won 3 Oscars. Another 35 wins & 58 nominations.",
        "paises": ["US", "GB", "HU"],
        "generos": ["Drama", "História"],
        "streamings": [
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 228, "nome": "Adrien Brody", "char": "László Tóth", "ordem": 1},
            {"person_id": 10569, "nome": "Felicity Jones", "char": "Erzsébet Tóth", "ordem": 2},
            {"person_id": 1283, "nome": "Guy Pearce", "char": "Harrison Lee Van Buren", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 23689, "nome": "Brady Corbet", "funcao": "DIRETOR"},
            {"person_id": 23689, "nome": "Brady Corbet", "funcao": "ROTEIRISTA"},
            {"person_id": 1205304, "nome": "Daniel Blumberg", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "INDICADO"},
            {"categoria": "Melhor Direção", "status": "INDICADO", "person_id": 23689},
            {"categoria": "Melhor Ator", "status": "VENCEDOR", "person_id": 228},
            {"categoria": "Melhor Trilha Sonora Original", "status": "VENCEDOR", "person_id": 1205304},
            {"categoria": "Melhor Roteiro Original", "status": "INDICADO", "person_id": 23689},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 1022789,
        "imdb_id": "tt22022452",
        "titulo": "Divertida Mente 2",
        "titulo_original": "Inside Out 2",
        "sinopse": "Riley agora é uma adolescente com novas emoções entrando na Sala de Controle: Ansiedade, Inveja, Tédio e Vergonha.",
        "poster_path": "/p5ozvmdgsmbWe0H8Xk7Rc8SCwAB.jpg",
        "release_date": "2024-06-14",
        "duracao_min": 96,
        "popularidade": 340.0,
        "imdb_rating": 7.6,
        "metascore": 73,
        "premios_texto": "Nominated for 1 Oscar. 18 wins & 32 nominations.",
        "paises": ["US"],
        "generos": ["Animação", "Família", "Comédia", "Aventura"],
        "streamings": [
            {"provider_id": 337, "nome": "Disney+", "modalidade": "ASSINATURA", "logo": "/7rwgEsUBqgqPq27j320xN9XbM68.jpg"},
        ],
        "elenco": [
            {"person_id": 48316, "nome": "Amy Poehler", "char": "Alegria (voz)", "ordem": 1},
            {"person_id": 1395995, "nome": "Maya Hawke", "char": "Ansiedade (voz)", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 1450367, "nome": "Kelsey Mann", "funcao": "DIRETOR"},
            {"person_id": 12890, "nome": "Meg LeFauve", "funcao": "ROTEIRISTA"},
            {"person_id": 1307, "nome": "Andrea Datzman", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Animação", "status": "INDICADO"},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 402431,
        "imdb_id": "tt4520988",
        "titulo": "Wicked",
        "titulo_original": "Wicked",
        "sinopse": "A história inédita de Elphaba, uma jovem incompreendida de pele verde incomum, e Glinda, uma garota popular e privilegiada.",
        "poster_path": "/b9xo966oVIrFtpevhLQ9XILcXTh.jpg",
        "release_date": "2024-11-22",
        "duracao_min": 160,
        "popularidade": 230.0,
        "imdb_rating": 8.0,
        "metascore": 73,
        "premios_texto": "Won 2 Oscars. Another 32 wins & 80 nominations.",
        "paises": ["US"],
        "generos": ["Fantasia", "Música", "Romance"],
        "streamings": [
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 125660, "nome": "Cynthia Erivo", "char": "Elphaba", "ordem": 1},
            {"person_id": 77855, "nome": "Ariana Grande", "char": "Glinda", "ordem": 2},
            {"person_id": 1047649, "nome": "Jonathan Bailey", "char": "Fiyero", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 5583, "nome": "Jon M. Chu", "funcao": "DIRETOR"},
            {"person_id": 11756, "nome": "Stephen Schwartz", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Atriz", "status": "INDICADO", "person_id": 125660},
            {"categoria": "Melhor Atriz Coadjuvante", "status": "INDICADO", "person_id": 77855},
            {"categoria": "Melhor Figurino", "status": "VENCEDOR"},
            {"categoria": "Melhor Design de Produção", "status": "VENCEDOR"},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 558449,
        "imdb_id": "tt9603212",
        "titulo": "Gladiador II",
        "titulo_original": "Gladiator II",
        "sinopse": "Anos após testemunhar a morte do herói Maximus, Lucius é forçado a entrar no Coliseu após sua casa ser conquistada pelos imperadores tirânicos.",
        "poster_path": "/41RyTMtScaSYJ5ZHwOrkv3NJKEv.jpg",
        "release_date": "2024-11-15",
        "duracao_min": 148,
        "popularidade": 290.0,
        "imdb_rating": 7.0,
        "metascore": 64,
        "premios_texto": "Nominated for 1 Oscar. 15 wins & 45 nominations.",
        "paises": ["GB", "US"],
        "generos": ["Ação", "Aventura", "Drama"],
        "streamings": [
            {"provider_id": 119, "nome": "Prime Video", "modalidade": "ASSINATURA", "logo": "/emthp39XA2zahYni5Yj810ehkn7.jpg"},
        ],
        "elenco": [
            {"person_id": 2182570, "nome": "Paul Mescal", "char": "Lucius", "ordem": 1},
            {"person_id": 17697, "nome": "Pedro Pascal", "char": "Marcus Acacius", "ordem": 2},
            {"person_id": 5292, "nome": "Denzel Washington", "char": "Macrinus", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 578, "nome": "Ridley Scott", "funcao": "DIRETOR"},
            {"person_id": 1284, "nome": "David Scarpa", "funcao": "ROTEIRISTA"},
            {"person_id": 5553, "nome": "Harry Gregson-Williams", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Figurino", "status": "INDICADO"},
            {"categoria": "Melhor Ator Coadjuvante", "status": "COTADO", "person_id": 5292},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 933260,
        "imdb_id": "tt17526714",
        "titulo": "A Substância",
        "titulo_original": "The Substance",
        "sinopse": "Uma celebridade em decadência decide usar uma droga misteriosa do mercado clandestino que gera uma versão mais jovem e perfeita de si mesma.",
        "poster_path": "/bVSOgrxasVJF6V71T7v2KfBRSzu.jpg",
        "release_date": "2024-09-20",
        "duracao_min": 140,
        "popularidade": 245.0,
        "imdb_rating": 7.5,
        "metascore": 78,
        "premios_texto": "Won 1 Oscar. Another 42 wins & 68 nominations.",
        "paises": ["GB", "US", "FR"],
        "generos": ["Terror", "Drama", "Ficção científica"],
        "streamings": [
            {"provider_id": 11, "nome": "MUBI", "modalidade": "ASSINATURA", "logo": "/bVR4ZES6V4E870UUCoxkZ8ZpDk.jpg"},
        ],
        "elenco": [
            {"person_id": 3416, "nome": "Demi Moore", "char": "Elisabeth Sparkle", "ordem": 1},
            {"person_id": 1248001, "nome": "Margaret Qualley", "char": "Sue", "ordem": 2},
            {"person_id": 1532, "nome": "Dennis Quaid", "char": "Harvey", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 1827453, "nome": "Coralie Fargeat", "funcao": "DIRETOR"},
            {"person_id": 1827453, "nome": "Coralie Fargeat", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "INDICADO"},
            {"categoria": "Melhor Direção", "status": "INDICADO", "person_id": 1827453},
            {"categoria": "Melhor Atriz", "status": "INDICADO", "person_id": 3416},
            {"categoria": "Melhor Roteiro Original", "status": "INDICADO", "person_id": 1827453},
            {"categoria": "Melhor Maquiagem e Penteados", "status": "VENCEDOR"},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 1034541,
        "imdb_id": "tt21379082",
        "titulo": "Sing Sing",
        "titulo_original": "Sing Sing",
        "sinopse": "Um grupo de homens encarcerados na prisão de segurança máxima de Sing Sing encontra propósito ao encenar uma peça de teatro original.",
        "poster_path": "/CZyMhVVpraYDptLpYXxXjgAuCH.jpg",
        "release_date": "2024-07-12",
        "duracao_min": 107,
        "popularidade": 120.0,
        "imdb_rating": 7.8,
        "metascore": 84,
        "premios_texto": "Nominated for 3 Oscars. 38 wins & 70 nominations.",
        "paises": ["US"],
        "generos": ["Drama"],
        "streamings": [
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 107567, "nome": "Colman Domingo", "char": "John 'Divine G' Whitfield", "ordem": 1},
            {"person_id": 2981775, "nome": "Clarence Maclin", "char": "Ele mesmo", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 1622059, "nome": "Greg Kwedar", "funcao": "DIRETOR"},
            {"person_id": 1622059, "nome": "Greg Kwedar", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Ator", "status": "INDICADO", "person_id": 107567},
            {"categoria": "Melhor Roteiro Adaptado", "status": "INDICADO", "person_id": 1622059},
        ],
    },
    {
        "ano_edicao": 2025,
        "tmdb_id": 786892,
        "imdb_id": "tt12037194",
        "titulo": "Furiosa: Uma Saga Mad Max",
        "titulo_original": "Furiosa: A Mad Max Saga",
        "sinopse": "A jovem Furiosa é arrebatada do Lugar Verde das Muitas Mães e cai nas mãos de uma grande Horda de Motoqueiros liderada pelo Senhor da Guerra Dementus.",
        "poster_path": "/iADOJ8Zymht2JPMoy3R7xceZprc.jpg",
        "release_date": "2024-05-24",
        "duracao_min": 148,
        "popularidade": 215.0,
        "imdb_rating": 7.6,
        "metascore": 79,
        "premios_texto": "18 wins & 45 nominations.",
        "paises": ["AU", "US"],
        "generos": ["Ação", "Aventura", "Ficção científica"],
        "streamings": [
            {"provider_id": 1899, "nome": "Max", "modalidade": "ASSINATURA", "logo": "/fksCUZ9QDWZMUwL2Lg3voCKfl8.jpg"},
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 1393273, "nome": "Anya Taylor-Joy", "char": "Furiosa", "ordem": 1},
            {"person_id": 74568, "nome": "Chris Hemsworth", "char": "Dementus", "ordem": 2},
            {"person_id": 84433, "nome": "Tom Burke", "char": "Praetorian Jack", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 20629, "nome": "George Miller", "funcao": "DIRETOR"},
            {"person_id": 20629, "nome": "George Miller", "funcao": "ROTEIRISTA"},
            {"person_id": 11846, "nome": "Tom Holkenborg", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhores Efeitos Visuais", "status": "COTADO"},
            {"categoria": "Melhor Figurino", "status": "COTADO"},
            {"categoria": "Melhor Som", "status": "COTADO"},
        ],
    },
    # ========================================================================
    # EDICAO 2024 (Janela: 2023-01-01 a 2023-12-31 | Cerimonia: 2024-03-10)
    # ========================================================================
    {
        "ano_edicao": 2024,
        "tmdb_id": 872585,
        "imdb_id": "tt15398776",
        "titulo": "Oppenheimer",
        "titulo_original": "Oppenheimer",
        "sinopse": "A história do físico americano J. Robert Oppenheimer, seu papel no Projeto Manhattan e o desenvolvimento da bomba atômica durante a Segunda Guerra Mundial.",
        "poster_path": "/8Gxv8gSFCU0XGDykEGv7zR1n2ua.jpg",
        "release_date": "2023-07-21",
        "duracao_min": 180,
        "popularidade": 310.0,
        "imdb_rating": 8.3,
        "metascore": 89,
        "premios_texto": "Won 7 Oscars. Another 340 wins & 410 nominations.",
        "paises": ["US", "GB"],
        "generos": ["Biografia", "Drama", "História"],
        "streamings": [
            {"provider_id": 119, "nome": "Prime Video", "modalidade": "ASSINATURA", "logo": "/emthp39XA2zahYni5Yj810ehkn7.jpg"},
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 2037, "nome": "Cillian Murphy", "char": "J. Robert Oppenheimer", "ordem": 1},
            {"person_id": 1245, "nome": "Robert Downey Jr.", "char": "Lewis Strauss", "ordem": 2},
            {"person_id": 5081, "nome": "Emily Blunt", "char": "Katherine Oppenheimer", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 525, "nome": "Christopher Nolan", "funcao": "DIRETOR"},
            {"person_id": 525, "nome": "Christopher Nolan", "funcao": "ROTEIRISTA"},
            {"person_id": 1338092, "nome": "Ludwig Göransson", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "VENCEDOR"},
            {"categoria": "Melhor Direção", "status": "VENCEDOR", "person_id": 525},
            {"categoria": "Melhor Ator", "status": "VENCEDOR", "person_id": 2037},
            {"categoria": "Melhor Ator Coadjuvante", "status": "VENCEDOR", "person_id": 1245},
            {"categoria": "Melhor Trilha Sonora Original", "status": "VENCEDOR", "person_id": 1338092},
        ],
    },
    {
        "ano_edicao": 2024,
        "tmdb_id": 792307,
        "imdb_id": "tt14230458",
        "titulo": "Pobres Criaturas",
        "titulo_original": "Poor Things",
        "sinopse": "A incrível evolução de Bella Baxter, uma jovem mulher ressuscitada pelo brilhante e heterodoxo cientista Dr. Godwin Baxter.",
        "poster_path": "/kCGlIMHnOm8JPXq3rXM6c5wMxcT.jpg",
        "release_date": "2023-12-08",
        "duracao_min": 141,
        "popularidade": 220.0,
        "imdb_rating": 7.9,
        "metascore": 87,
        "premios_texto": "Won 4 Oscars. Another 120 wins & 230 nominations.",
        "paises": ["US", "GB", "IE"],
        "generos": ["Comédia", "Fantasia", "Ficção científica", "Romance"],
        "streamings": [
            {"provider_id": 337, "nome": "Disney+", "modalidade": "ASSINATURA", "logo": "/7rwgEsUBqgqPq27j320xN9XbM68.jpg"},
        ],
        "elenco": [
            {"person_id": 54693, "nome": "Emma Stone", "char": "Bella Baxter", "ordem": 1},
            {"person_id": 103, "nome": "Mark Ruffalo", "char": "Duncan Wedderburn", "ordem": 2},
            {"person_id": 5293, "nome": "Willem Dafoe", "char": "Dr. Godwin Baxter", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 122423, "nome": "Yorgos Lanthimos", "funcao": "DIRETOR"},
            {"person_id": 215620, "nome": "Tony McNamara", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "INDICADO"},
            {"categoria": "Melhor Direção", "status": "INDICADO", "person_id": 122423},
            {"categoria": "Melhor Atriz", "status": "VENCEDOR", "person_id": 54693},
            {"categoria": "Melhor Figurino", "status": "VENCEDOR"},
            {"categoria": "Melhor Design de Produção", "status": "VENCEDOR"},
        ],
    },
    {
        "ano_edicao": 2024,
        "tmdb_id": 915935,
        "imdb_id": "tt17009710",
        "titulo": "Anatomia de uma Queda",
        "titulo_original": "Anatomy of a Fall",
        "sinopse": "Uma mulher é julgada pelo assassinato de seu marido, e seu filho cego enfrenta um dilema moral como única testemunha.",
        "poster_path": "/kQs6keheMwCxJxrzV83VUwFtHkB.jpg",
        "release_date": "2023-08-23",
        "duracao_min": 151,
        "popularidade": 190.0,
        "imdb_rating": 7.7,
        "metascore": 86,
        "premios_texto": "Won 1 Oscar. Another 98 wins & 150 nominations.",
        "paises": ["FR"],
        "generos": ["Crime", "Drama", "Mistério", "Thriller"],
        "streamings": [
            {"provider_id": 119, "nome": "Prime Video", "modalidade": "ASSINATURA", "logo": "/emthp39XA2zahYni5Yj810ehkn7.jpg"},
        ],
        "elenco": [
            {"person_id": 117240, "nome": "Sandra Hüller", "char": "Sandra Voyter", "ordem": 1},
            {"person_id": 117488, "nome": "Swann Arlaud", "char": "Vincent Renzi", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 1192603, "nome": "Justine Triet", "funcao": "DIRETOR"},
            {"person_id": 1192603, "nome": "Justine Triet", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "INDICADO"},
            {"categoria": "Melhor Direção", "status": "INDICADO", "person_id": 1192603},
            {"categoria": "Melhor Atriz", "status": "INDICADO", "person_id": 117240},
            {"categoria": "Melhor Roteiro Original", "status": "VENCEDOR", "person_id": 1192603},
        ],
    },
    # ========================================================================
    # EDICAO 2027 (Janela: 2026-01-01 a 2026-12-31 | Cerimonia: 2027-03-14)
    # Temporada vigente (99a Edicao): 12 obras reais de 2026 com posteres
    # verificados na TMDB, combinando 10 LANCADOS e 2 estreias FUTURAS (RN1/RN6)
    # ========================================================================
    {
        "ano_edicao": 2027,
        "tmdb_id": 1316092,
        "imdb_id": "tt32897959",
        "titulo": "O Morro dos Ventos Uivantes",
        "titulo_original": "Wuthering Heights",
        "sinopse": "Releitura gótica e intensa do clássico romance de Emily Brontë, acompanhando a paixão obsessiva entre Catherine Earnshaw e Heathcliff nas charnecas inglesas.",
        "poster_path": "/762vOiAWzosAH95sKLzUqYaAoHR.jpg",
        "release_date": "2026-02-13",
        "duracao_min": 134,
        "popularidade": 215.0,
        "imdb_rating": 7.4,
        "metascore": 77,
        "premios_texto": "8 wins & 24 nominations.",
        "paises": ["GB", "US"],
        "generos": ["Drama", "Romance"],
        "streamings": [
            {"provider_id": 1899, "nome": "Max", "modalidade": "ASSINATURA", "logo": "/fksCUZ9QDWZMUwL2Lg3voCKfl8.jpg"},
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 23435, "nome": "Margot Robbie", "char": "Catherine Earnshaw", "ordem": 1},
            {"person_id": 2034418, "nome": "Jacob Elordi", "char": "Heathcliff", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 1090773, "nome": "Emerald Fennell", "funcao": "DIRETOR"},
            {"person_id": 1090773, "nome": "Emerald Fennell", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Atriz", "status": "COTADO", "person_id": 23435},
            {"categoria": "Melhor Figurino", "status": "COTADO"},
            {"categoria": "Melhor Design de Produção", "status": "COTADO"},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1159831,
        "imdb_id": "tt30851137",
        "titulo": "A Noiva!",
        "titulo_original": "The Bride!",
        "sinopse": "Na Chicago da década de 1930, Frankenstein busca a ajuda da Dra. Euphronius para criar uma companheira, desencadeando um romance explosivo e fora de controle.",
        "poster_path": "/vcdnSEcm0f0shJohkJnrOBcCq1m.jpg",
        "release_date": "2026-03-06",
        "duracao_min": 128,
        "popularidade": 195.0,
        "imdb_rating": 7.5,
        "metascore": 76,
        "premios_texto": "9 wins & 22 nominations.",
        "paises": ["US"],
        "generos": ["Drama", "Terror", "Romance"],
        "streamings": [
            {"provider_id": 1899, "nome": "Max", "modalidade": "ASSINATURA", "logo": "/fksCUZ9QDWZMUwL2Lg3voCKfl8.jpg"},
        ],
        "elenco": [
            {"person_id": 1498158, "nome": "Jessie Buckley", "char": "A Noiva", "ordem": 1},
            {"person_id": 3894, "nome": "Christian Bale", "char": "Monstro de Frankenstein", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 1579, "nome": "Maggie Gyllenhaal", "funcao": "DIRETOR"},
            {"person_id": 1579, "nome": "Maggie Gyllenhaal", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Atriz", "status": "COTADO", "person_id": 1498158},
            {"categoria": "Melhor Maquiagem e Penteados", "status": "COTADO"},
            {"categoria": "Melhor Figurino", "status": "COTADO"},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1327819,
        "imdb_id": "tt26443616",
        "titulo": "Cara de Um, Focinho de Outro",
        "titulo_original": "Hoppers",
        "sinopse": "Uma jovem apaixonada pela natureza transfere sua consciência para um castor robótico realista para desvendar segredos do reino animal e salvar seu habitat.",
        "poster_path": "/ftPFJBGbldoWiiPrmesW96zBzdH.jpg",
        "release_date": "2026-03-06",
        "duracao_min": 102,
        "popularidade": 180.0,
        "imdb_rating": 7.6,
        "metascore": 78,
        "premios_texto": "7 wins & 18 nominations.",
        "paises": ["US"],
        "generos": ["Animação", "Comédia", "Ficção científica", "Família"],
        "streamings": [
            {"provider_id": 337, "nome": "Disney+", "modalidade": "ASSINATURA", "logo": "/7rwgEsUBqgqPq27j320xN9XbM68.jpg"},
        ],
        "elenco": [
            {"person_id": 1240499, "nome": "Piper Curda", "char": "Mabel (voz)", "ordem": 1},
            {"person_id": 222121, "nome": "Bobby Moynihan", "char": "Rei George (voz)", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 1262594, "nome": "Daniel Chong", "funcao": "DIRETOR"},
            {"person_id": 1262594, "nome": "Daniel Chong", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Animação", "status": "COTADO"},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 687163,
        "imdb_id": "tt12042730",
        "titulo": "Devoradores de Estrelas",
        "titulo_original": "Project Hail Mary",
        "sinopse": "O professor de ciências Ryland Grace desperta sozinho em uma nave espacial a anos-luz da Terra sem memória e precisa cumprir uma missão desesperada para salvar o Sol.",
        "poster_path": "/2i8uru7rlbHKaoIbC2V4FZLT7uW.jpg",
        "release_date": "2026-03-20",
        "duracao_min": 146,
        "popularidade": 295.0,
        "imdb_rating": 8.3,
        "metascore": 86,
        "premios_texto": "21 wins & 46 nominations.",
        "paises": ["US"],
        "generos": ["Ficção científica", "Aventura", "Drama"],
        "streamings": [
            {"provider_id": 119, "nome": "Prime Video", "modalidade": "ASSINATURA", "logo": "/emthp39XA2zahYni5Yj810ehkn7.jpg"},
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "COMPRA", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 30614, "nome": "Ryan Gosling", "char": "Ryland Grace", "ordem": 1},
            {"person_id": 117240, "nome": "Sandra Hüller", "char": "Eva Stratt", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 107446, "nome": "Phil Lord", "funcao": "DIRETOR"},
            {"person_id": 107447, "nome": "Christopher Miller", "funcao": "DIRETOR"},
            {"person_id": 1706, "nome": "Drew Goddard", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "COTADO"},
            {"categoria": "Melhor Ator", "status": "COTADO", "person_id": 30614},
            {"categoria": "Melhor Atriz Coadjuvante", "status": "COTADO", "person_id": 117240},
            {"categoria": "Melhor Roteiro Adaptado", "status": "COTADO", "person_id": 1706},
            {"categoria": "Melhores Efeitos Visuais", "status": "COTADO"},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1325734,
        "imdb_id": "tt33071426",
        "titulo": "O Drama",
        "titulo_original": "The Drama",
        "sinopse": "Às vésperas do casamento, um casal aparentemente perfeito vê sua relação entrar em colapso após revelações inesperadas que testam todos os seus limites.",
        "poster_path": "/tM3hbeEwJZdQAjwwt5UjFn638AY.jpg",
        "release_date": "2026-04-03",
        "duracao_min": 114,
        "popularidade": 170.0,
        "imdb_rating": 7.7,
        "metascore": 81,
        "premios_texto": "11 wins & 29 nominations.",
        "paises": ["US"],
        "generos": ["Drama", "Comédia", "Romance"],
        "streamings": [
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
            {"provider_id": 3, "nome": "Google Play", "modalidade": "COMPRA", "logo": "/tbEdFQDwx5LEVr8Wp68X09DTUm1.jpg"},
        ],
        "elenco": [
            {"person_id": 505710, "nome": "Zendaya", "char": "Emma", "ordem": 1},
            {"person_id": 11288, "nome": "Robert Pattinson", "char": "Charlie", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 1433818, "nome": "Kristoffer Borgli", "funcao": "DIRETOR"},
            {"person_id": 1433818, "nome": "Kristoffer Borgli", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Roteiro Original", "status": "COTADO", "person_id": 1433818},
            {"categoria": "Melhor Atriz", "status": "COTADO", "person_id": 505710},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 936075,
        "imdb_id": "tt11378946",
        "titulo": "Michael",
        "titulo_original": "Michael",
        "sinopse": "Cinebiografia que percorre a trajetória artística, as performances icônicas e os bastidores complexos da vida de Michael Jackson, o Rei do Pop.",
        "poster_path": "/gKWVxVJ5Q0JcQKj2Z8Hu5Qwo7s2.jpg",
        "release_date": "2026-04-24",
        "duracao_min": 152,
        "popularidade": 265.0,
        "imdb_rating": 7.6,
        "metascore": 72,
        "premios_texto": "10 wins & 26 nominations.",
        "paises": ["US"],
        "generos": ["Biografia", "Drama", "Música"],
        "streamings": [
            {"provider_id": 119, "nome": "Prime Video", "modalidade": "ASSINATURA", "logo": "/emthp39XA2zahYni5Yj810ehkn7.jpg"},
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
        ],
        "elenco": [
            {"person_id": 3882055, "nome": "Jaafar Jackson", "char": "Michael Jackson", "ordem": 1},
            {"person_id": 107567, "nome": "Colman Domingo", "char": "Joe Jackson", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 10965, "nome": "Antoine Fuqua", "funcao": "DIRETOR"},
            {"person_id": 916, "nome": "John Logan", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Ator Coadjuvante", "status": "COTADO", "person_id": 107567},
            {"categoria": "Melhor Som", "status": "COTADO"},
            {"categoria": "Melhor Maquiagem e Penteados", "status": "COTADO"},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1275779,
        "imdb_id": "tt32159989",
        "titulo": "Dia D",
        "titulo_original": "Disclosure Day",
        "sinopse": "Suspense de ficção científica dirigido por Steven Spielberg que acompanha o impacto global no momento em que a humanidade recebe a confirmação oficial de vida extraterrestre.",
        "poster_path": "/pmff1wjKrgJi92PPr346lAifzlg.jpg",
        "release_date": "2026-06-12",
        "duracao_min": 138,
        "popularidade": 275.0,
        "imdb_rating": 7.9,
        "metascore": 83,
        "premios_texto": "14 wins & 34 nominations.",
        "paises": ["US"],
        "generos": ["Ficção científica", "Drama", "Thriller"],
        "streamings": [
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "ALUGUEL", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
            {"provider_id": 3, "nome": "Google Play", "modalidade": "COMPRA", "logo": "/tbEdFQDwx5LEVr8Wp68X09DTUm1.jpg"},
        ],
        "elenco": [
            {"person_id": 5081, "nome": "Emily Blunt", "char": "Dra. Claire Vance", "ordem": 1},
            {"person_id": 1394695, "nome": "Josh O'Connor", "char": "Ethan Cole", "ordem": 2},
            {"person_id": 5472, "nome": "Colin Firth", "char": "Diretor Alistair Hayes", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 488, "nome": "Steven Spielberg", "funcao": "DIRETOR"},
            {"person_id": 508, "nome": "David Koepp", "funcao": "ROTEIRISTA"},
            {"person_id": 491, "nome": "John Williams", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "COTADO"},
            {"categoria": "Melhor Direção", "status": "COTADO", "person_id": 488},
            {"categoria": "Melhor Trilha Sonora Original", "status": "COTADO", "person_id": 491},
            {"categoria": "Melhor Som", "status": "COTADO"},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1084244,
        "imdb_id": "tt29355505",
        "titulo": "Toy Story 5",
        "titulo_original": "Toy Story 5",
        "sinopse": "Woody, Buzz Lightyear e Jessie encaram um novo desafio para a imaginação infantil quando dispositivos eletrônicos passam a disputar a atenção das crianças.",
        "poster_path": "/jTN1hdfP88Km63waezqIN1uUqT3.jpg",
        "release_date": "2026-06-19",
        "duracao_min": 105,
        "popularidade": 310.0,
        "imdb_rating": 7.8,
        "metascore": 80,
        "premios_texto": "12 wins & 25 nominations.",
        "paises": ["US"],
        "generos": ["Animação", "Aventura", "Comédia", "Família"],
        "streamings": [
            {"provider_id": 337, "nome": "Disney+", "modalidade": "ASSINATURA", "logo": "/7rwgEsUBqgqPq27j320xN9XbM68.jpg"},
        ],
        "elenco": [
            {"person_id": 31, "nome": "Tom Hanks", "char": "Woody (voz)", "ordem": 1},
            {"person_id": 12898, "nome": "Tim Allen", "char": "Buzz Lightyear (voz)", "ordem": 2},
        ],
        "equipe": [
            {"person_id": 7, "nome": "Andrew Stanton", "funcao": "DIRETOR"},
            {"person_id": 7, "nome": "Andrew Stanton", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Animação", "status": "COTADO"},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1368337,
        "imdb_id": "tt33764258",
        "titulo": "A Odisseia",
        "titulo_original": "The Odyssey",
        "sinopse": "Adaptação épica do poema de Homero filmada em IMAX que acompanha a longa e perigosa jornada de retorno de Odisseu para Ítaca após a Guerra de Troia.",
        "poster_path": "/rKg1iPC0xrmyd9cZYvcil8d9I6W.jpg",
        "release_date": "2026-07-17",
        "duracao_min": 172,
        "popularidade": 380.0,
        "imdb_rating": 8.4,
        "metascore": 88,
        "premios_texto": "31 wins & 64 nominations.",
        "paises": ["US", "GB"],
        "generos": ["Drama", "História", "Aventura"],
        "streamings": [
            {"provider_id": 2, "nome": "Apple TV", "modalidade": "COMPRA", "logo": "/peURlLlr8jggOwK53fJ5wdQl05y.jpg"},
            {"provider_id": 3, "nome": "Google Play", "modalidade": "ALUGUEL", "logo": "/tbEdFQDwx5LEVr8Wp68X09DTUm1.jpg"},
        ],
        "elenco": [
            {"person_id": 1892, "nome": "Matt Damon", "char": "Odisseu", "ordem": 1},
            {"person_id": 1136406, "nome": "Tom Holland", "char": "Telêmaco", "ordem": 2},
            {"person_id": 1813, "nome": "Anne Hathaway", "char": "Penélope", "ordem": 3},
            {"person_id": 505710, "nome": "Zendaya", "char": "Atena", "ordem": 4},
        ],
        "equipe": [
            {"person_id": 525, "nome": "Christopher Nolan", "funcao": "DIRETOR"},
            {"person_id": 525, "nome": "Christopher Nolan", "funcao": "ROTEIRISTA"},
            {"person_id": 1338092, "nome": "Ludwig Göransson", "funcao": "COMPOSITOR"},
            {"person_id": 74401, "nome": "Hoyte van Hoytema", "funcao": "DIRETOR_FOTOGRAFIA"},
            {"person_id": 1357062, "nome": "Jennifer Lame", "funcao": "MONTADOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "COTADO"},
            {"categoria": "Melhor Direção", "status": "COTADO", "person_id": 525},
            {"categoria": "Melhor Ator", "status": "COTADO", "person_id": 1892},
            {"categoria": "Melhor Fotografia", "status": "COTADO", "person_id": 74401},
            {"categoria": "Melhor Montagem", "status": "COTADO", "person_id": 1357062},
            {"categoria": "Melhor Trilha Sonora Original", "status": "COTADO", "person_id": 1338092},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1248832,
        "imdb_id": "tt31450459",
        "titulo": "Digger",
        "titulo_original": "Digger",
        "sinopse": "Sátira ácida dirigida por Alejandro G. Iñárritu sobre o homem mais poderoso do mundo tentando provar que é o salvador da humanidade antes que o desastre que ele próprio provocou destrua tudo.",
        "poster_path": "/2qelG58fO3tOSPrDVzOW8hfxY3V.jpg",
        "release_date": "2026-10-02",
        "duracao_min": 144,
        "popularidade": 240.0,
        "imdb_rating": 8.1,
        "metascore": 85,
        "premios_texto": "19 wins & 42 nominations.",
        "paises": ["US", "GB"],
        "generos": ["Drama", "Comédia"],
        "streamings": [
            {"provider_id": 1899, "nome": "Max", "modalidade": "ASSINATURA", "logo": "/fksCUZ9QDWZMUwL2Lg3voCKfl8.jpg"},
        ],
        "elenco": [
            {"person_id": 500, "nome": "Tom Cruise", "char": "Digger Rockwell", "ordem": 1},
            {"person_id": 117240, "nome": "Sandra Hüller", "char": "Elena", "ordem": 2},
            {"person_id": 88124, "nome": "Jesse Plemons", "char": "Martin", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 223, "nome": "Alejandro G. Iñárritu", "funcao": "DIRETOR"},
            {"person_id": 223, "nome": "Alejandro G. Iñárritu", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "COTADO"},
            {"categoria": "Melhor Direção", "status": "COTADO", "person_id": 223},
            {"categoria": "Melhor Ator", "status": "COTADO", "person_id": 500},
            {"categoria": "Melhor Roteiro Original", "status": "COTADO", "person_id": 223},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1170608,
        "imdb_id": "tt29805162",
        "titulo": "Duna: Parte Três",
        "titulo_original": "Dune: Part Three",
        "sinopse": "Doze anos após ascender ao trono imperial, Paul Atreides enfrenta as consequências políticas e espirituais de sua guerra santa em Arrakis.",
        "poster_path": "/1vqK5KEGbD8ItrxHZnvuvvdBhKe.jpg",
        "release_date": "2026-12-18",
        "duracao_min": None,
        "popularidade": 340.0,
        "imdb_rating": None,
        "metascore": None,
        "premios_texto": None,
        "paises": ["US", "CA"],
        "generos": ["Drama", "Ficção científica", "Aventura"],
        "streamings": [],
        "elenco": [
            {"person_id": 1190668, "nome": "Timothée Chalamet", "char": "Paul Atreides", "ordem": 1},
            {"person_id": 505710, "nome": "Zendaya", "char": "Chani", "ordem": 2},
            {"person_id": 1373737, "nome": "Florence Pugh", "char": "Princesa Irulan", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 137427, "nome": "Denis Villeneuve", "funcao": "DIRETOR"},
            {"person_id": 137427, "nome": "Denis Villeneuve", "funcao": "ROTEIRISTA"},
            {"person_id": 947, "nome": "Hans Zimmer", "funcao": "COMPOSITOR"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Filme", "status": "COTADO"},
            {"categoria": "Melhor Direção", "status": "COTADO", "person_id": 137427},
            {"categoria": "Melhor Trilha Sonora Original", "status": "COTADO", "person_id": 947},
        ],
    },
    {
        "ano_edicao": 2027,
        "tmdb_id": 1421903,
        "imdb_id": "tt35521922",
        "titulo": "Lobis-Homem",
        "titulo_original": "Werwulf",
        "sinopse": "Na Inglaterra rural do século XIII, um vilarejo isolado é assombrado por uma criatura misteriosa enquanto superstições e paranoia tomam conta da comunidade.",
        "poster_path": "/qAvCgWOCzBGnhHIEkaWBSxhEEEk.jpg",
        "release_date": "2026-12-25",
        "duracao_min": None,
        "popularidade": 165.0,
        "imdb_rating": None,
        "metascore": None,
        "premios_texto": None,
        "paises": ["US", "GB"],
        "generos": ["Drama", "História", "Terror"],
        "streamings": [],
        "elenco": [
            {"person_id": 27428, "nome": "Aaron Taylor-Johnson", "char": "Morador do Vilarejo", "ordem": 1},
            {"person_id": 1350794, "nome": "Lily-Rose Depp", "char": "Aldeã", "ordem": 2},
            {"person_id": 5293, "nome": "Willem Dafoe", "char": "Ancião", "ordem": 3},
        ],
        "equipe": [
            {"person_id": 138781, "nome": "Robert Eggers", "funcao": "DIRETOR"},
            {"person_id": 138781, "nome": "Robert Eggers", "funcao": "ROTEIRISTA"},
        ],
        "candidaturas": [
            {"categoria": "Melhor Direção", "status": "COTADO", "person_id": 138781},
            {"categoria": "Melhor Figurino", "status": "COTADO"},
            {"categoria": "Melhor Maquiagem e Penteados", "status": "COTADO"},
        ],
    },
]


def executar_carga_demo(ano_edicao: Optional[int] = None) -> int:
    """
    Popula amostra offline coerente com todas as RNs (uma transacao por filme).
    Se ano_edicao for informado, carrega apenas os filmes daquela edicao; caso contrario,
    carrega todas as edicoes presentes na amostra (2024, 2025 e 2027).
    """
    filmes_alvo = [f for f in AMOSTRA_FILMES_DEMO if ano_edicao is None or f["ano_edicao"] == ano_edicao]
    if not filmes_alvo:
        print(f"Nenhum filme de demonstração encontrado para a edição {ano_edicao}. Edições na amostra: 2024, 2025, 2027.")
        return 0

    alvo_desc = f"Edição {ano_edicao}" if ano_edicao else "Edições 2024, 2025 e 2027"
    print(f"Iniciando carga em modo DEMO ({alvo_desc} — {len(filmes_alvo)} filmes)...")

    with get_db_cursor(commit=False) as cur:
        cur.execute("SELECT id_genero, nome, peso_academia FROM genero;")
        generos_dict = {row["nome"]: (int(row["id_genero"]), float(row["peso_academia"])) for row in cur.fetchall()}

        cur.execute("SELECT id_categoria, nome FROM categoria;")
        cat_dict = {row["nome"]: int(row["id_categoria"]) for row in cur.fetchall()}

    filmes_inseridos = 0
    for f in filmes_alvo:
        pesos_g = [generos_dict[g][1] for g in f["generos"] if g in generos_dict]
        score = calcular_oscar_buzz_score(
            popularity=f["popularidade"],
            generos_pesos=pesos_g,
            imdb_rating=f["imdb_rating"],
            metascore=f["metascore"],
            awards_text=f["premios_texto"],
        )

        # Unidade transacional por filme (Secao 4.3.3)
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO filme (
                    tmdb_id, imdb_id, titulo, titulo_original, sinopse, poster_path,
                    release_date, duracao_min, popularidade, imdb_rating, metascore,
                    premios_texto, oscar_buzz_score, ano_edicao
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tmdb_id) DO UPDATE SET
                    imdb_id = EXCLUDED.imdb_id,
                    titulo = EXCLUDED.titulo,
                    titulo_original = EXCLUDED.titulo_original,
                    sinopse = EXCLUDED.sinopse,
                    poster_path = EXCLUDED.poster_path,
                    release_date = EXCLUDED.release_date,
                    duracao_min = EXCLUDED.duracao_min,
                    popularidade = EXCLUDED.popularidade,
                    imdb_rating = EXCLUDED.imdb_rating,
                    metascore = EXCLUDED.metascore,
                    premios_texto = EXCLUDED.premios_texto,
                    oscar_buzz_score = EXCLUDED.oscar_buzz_score,
                    ano_edicao = EXCLUDED.ano_edicao;
                """,
                (
                    f["tmdb_id"],
                    f["imdb_id"],
                    f["titulo"],
                    f["titulo_original"],
                    f["sinopse"],
                    f["poster_path"],
                    f["release_date"],
                    f["duracao_min"],
                    f["popularidade"],
                    f["imdb_rating"],
                    f["metascore"],
                    f["premios_texto"],
                    score,
                    f["ano_edicao"],
                ),
            )

            cur.execute("DELETE FROM filme_pais_origem WHERE tmdb_id = %s;", (f["tmdb_id"],))
            for p in f["paises"]:
                cur.execute(
                    "INSERT INTO filme_pais_origem (tmdb_id, codigo_pais) VALUES (%s, %s) ON CONFLICT DO NOTHING;",
                    (f["tmdb_id"], p),
                )

            cur.execute("DELETE FROM filme_genero WHERE tmdb_id = %s;", (f["tmdb_id"],))
            for g_nome in f["generos"]:
                if g_nome in generos_dict:
                    cur.execute(
                        "INSERT INTO filme_genero (tmdb_id, id_genero) VALUES (%s, %s) ON CONFLICT DO NOTHING;",
                        (f["tmdb_id"], generos_dict[g_nome][0]),
                    )

            cur.execute("DELETE FROM disponibilidade WHERE tmdb_id = %s;", (f["tmdb_id"],))
            for st in f["streamings"]:
                cur.execute(
                    """
                    INSERT INTO plataforma (provider_id, nome, logo_path)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (provider_id) DO UPDATE SET
                        nome = EXCLUDED.nome,
                        logo_path = EXCLUDED.logo_path;
                    """,
                    (st["provider_id"], st["nome"], st["logo"]),
                )
                cur.execute(
                    """
                    INSERT INTO disponibilidade (tmdb_id, provider_id, modalidade, data_coleta)
                    VALUES (%s, %s, %s, CURRENT_DATE)
                    ON CONFLICT (tmdb_id, provider_id, modalidade) DO NOTHING;
                    """,
                    (f["tmdb_id"], st["provider_id"], st["modalidade"]),
                )

            for at in f["elenco"]:
                cur.execute(
                    """
                    INSERT INTO profissional (tmdb_person_id, nome, profile_path, known_for_department)
                    VALUES (%s, %s, NULL, 'Acting')
                    ON CONFLICT (tmdb_person_id) DO UPDATE SET nome = EXCLUDED.nome;
                    """,
                    (at["person_id"], at["nome"]),
                )
                cur.execute(
                    """
                    INSERT INTO credito (tmdb_id, tmdb_person_id, funcao, character_name, ordem_elenco)
                    VALUES (%s, %s, 'ELENCO', %s, %s)
                    ON CONFLICT (tmdb_id, tmdb_person_id, funcao) DO UPDATE SET
                        character_name = EXCLUDED.character_name,
                        ordem_elenco = EXCLUDED.ordem_elenco;
                    """,
                    (f["tmdb_id"], at["person_id"], at["char"], at["ordem"]),
                )

            for eq in f["equipe"]:
                cur.execute(
                    """
                    INSERT INTO profissional (tmdb_person_id, nome, profile_path, known_for_department)
                    VALUES (%s, %s, NULL, %s)
                    ON CONFLICT (tmdb_person_id) DO UPDATE SET nome = EXCLUDED.nome;
                    """,
                    (eq["person_id"], eq["nome"], eq["funcao"]),
                )
                cur.execute(
                    """
                    INSERT INTO credito (tmdb_id, tmdb_person_id, funcao, character_name, ordem_elenco)
                    VALUES (%s, %s, %s, NULL, NULL)
                    ON CONFLICT (tmdb_id, tmdb_person_id, funcao) DO NOTHING;
                    """,
                    (f["tmdb_id"], eq["person_id"], eq["funcao"]),
                )

            # Remove candidaturas anteriores do filme antes de reinserir (evita conflito de transicao RN6 em reexecucao demo)
            cur.execute("DELETE FROM candidatura WHERE tmdb_id = %s;", (f["tmdb_id"],))
            seq_por_cat = {}
            for cand in f["candidaturas"]:
                cat_nome = cand["categoria"]
                if cat_nome in cat_dict:
                    cat_id = cat_dict[cat_nome]
                    seq_por_cat[cat_id] = seq_por_cat.get(cat_id, 0) + 1
                    cur.execute(
                        """
                        INSERT INTO candidatura (tmdb_id, id_categoria, seq_candidatura, tmdb_person_id, status)
                        VALUES (%s, %s, %s, %s, %s);
                        """,
                        (f["tmdb_id"], cat_id, seq_por_cat[cat_id], cand.get("person_id"), cand["status"]),
                    )

        filmes_inseridos += 1
        print(f"  -> [Edição {f['ano_edicao']} | {score:5.2f} Buzz] '{f['titulo']}' sincronizado.")

    print(f"\nSucesso: {filmes_inseridos} filmes populados no banco em conformidade com RN1-RN15!")
    return filmes_inseridos


def executar_carga_live(
    ano_edicao: int,
    etapa: str = "todas",
    popularidade_minima: float = 5.0,
    limite: Optional[int] = None,
    ignorar_checkpoint: bool = False,
) -> None:
    """
    Executa a ingestao real a partir das fontes publicas (TMDB e OMDb) com advisory lock:
      A3 (plataformas) -> A5 (filmes e creditos) -> A6 (notas OMDb) -> A7 (streaming BR).
    """
    precisa_tmdb = etapa in ("todas", "plataformas", "tmdb", "streaming")
    precisa_omdb = etapa in ("todas", "omdb")

    if precisa_tmdb and not settings.TMDB_API_KEY:
        raise RuntimeError(
            "TMDB_API_KEY não configurada no .env. "
            "Informe sua chave da TMDB para carga --live ou utilize --demo para amostra offline."
        )

    if etapa == "omdb" and not settings.OMDB_API_KEY:
        raise RuntimeError("OMDB_API_KEY não configurada no .env para executar a etapa A6 (omdb).")

    print(f"Iniciando carga LIVE para a Edição {ano_edicao} (etapa={etapa})...")
    with adquirir_trava_carga(get_connection):
        if etapa in ("todas", "plataformas"):
            print("\n[A3] Carregando plataformas de streaming do Brasil (TMDB)...")
            with get_db_cursor(commit=True) as cur:
                res_a3 = carregar_plataformas_tmdb(cur, settings.TMDB_API_KEY)
            print(f"  -> Plataformas inseridas: {res_a3['inseridas']} | atualizadas: {res_a3['atualizadas']}")

        if etapa in ("todas", "tmdb"):
            print(f"\n[A5] Sincronizando filmes, profissionais e créditos (piso popularidade >= {popularidade_minima})...")
            res_a5 = sincronizar_filmes_temporada(
                ano_edicao=ano_edicao,
                api_key=settings.TMDB_API_KEY,
                popularidade_minima=popularidade_minima,
                max_filmes=limite,
                retomar_checkpoint=not ignorar_checkpoint,
            )
            print(
                f"  -> Inseridos: {res_a5['inseridos']} | Atualizados: {res_a5['atualizados']} | "
                f"Reassociados: {res_a5['reassociados']} | Pendentes (RN8): {res_a5['pendentes']} | "
                f"Quarentena: {res_a5['quarentena']}"
            )
            print(
                f"  -> Créditos gravados: {res_a5['creditos_gravados']} | "
                f"Créditos removidos: {res_a5['creditos_removidos']}"
            )
            if res_a5["removidos_fonte"]:
                print(f"  -> Aviso (404 na TMDB, mantidos na base): {res_a5['removidos_fonte']}")
            if res_a5["interrompido_quarentena"]:
                print("  -> ALERTA: A5 interrompida pelo disjuntor de >20% de registros em quarentena!")

        if precisa_omdb:
            if not settings.OMDB_API_KEY:
                print("\n[A6] Aviso: OMDB_API_KEY ausente no .env — etapa de notas OMDb pulada.")
            else:
                print("\n[A6] Atualizando avaliações críticas e prêmios (OMDb)...")
                res_a6 = atualizar_avaliacoes_criticas(
                    ano_edicao=ano_edicao,
                    api_key=settings.OMDB_API_KEY,
                    max_requisicoes=limite,
                )
                print(
                    f"  -> Atualizados: {res_a6['atualizados']} | Sem imdb_id: {res_a6['ignorados_sem_imdb']} | "
                    f"Quarentena: {res_a6['quarentena']}"
                )
                if res_a6["limite_diario_atingido"]:
                    print("  -> Aviso: Limite diário do plano gratuito da OMDb atingido; restante fica para a próxima execução.")
                if res_a6["interrompido_quarentena"]:
                    print("  -> ALERTA: A6 interrompida pelo disjuntor de >20% de registros em quarentena!")

        if etapa in ("todas", "streaming"):
            print("\n[A7] Atualizando catálogo de streaming no Brasil (TMDB/JustWatch)...")
            res_a7 = atualizar_catalogo_streaming(ano_edicao=ano_edicao, api_key=settings.TMDB_API_KEY)
            print(
                f"  -> Filmes verificados: {res_a7['filmes']} | Ofertas inseridas: {res_a7['inseridas']} | "
                f"Mantidas: {res_a7['mantidas']} | Removidas: {res_a7['removidas']} | Erros HTTP: {res_a7['erros']}"
            )

    print("\nCarga LIVE finalizada com sucesso.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Script Unificado de Carga de Dados do Oscar Tracker (A3, A5, A6, A7)")
    parser.add_argument("--demo", action="store_true", help="Executa carga offline de amostra coerente com RN1-RN15")
    parser.add_argument("--ano", type=int, default=None, help="Ano da edição do Oscar (padrão no modo live: 2027; no demo: todas)")
    parser.add_argument(
        "--etapa",
        choices=["todas", "plataformas", "tmdb", "omdb", "streaming"],
        default="todas",
        help="Etapa específica da carga live (A3=plataformas, A5=tmdb, A6=omdb, A7=streaming)",
    )
    parser.add_argument(
        "--popularidade-minima",
        type=float,
        default=5.0,
        help="Piso de popularidade TMDB para A5 (padrão: 5.0)",
    )
    parser.add_argument(
        "--limite",
        type=int,
        default=None,
        help="Limita a quantidade máxima de filmes processados em A5/A6 (útil para testes rápidos)",
    )
    parser.add_argument(
        "--ignorar-checkpoint",
        action="store_true",
        help="Ignora checkpoint anterior de A5 e reprocessa a edição do início",
    )
    args = parser.parse_args()

    if args.demo:
        executar_carga_demo(ano_edicao=args.ano)
        return

    ano_live = args.ano if args.ano is not None else 2027
    try:
        executar_carga_live(
            ano_edicao=ano_live,
            etapa=args.etapa,
            popularidade_minima=args.popularidade_minima,
            limite=args.limite,
            ignorar_checkpoint=args.ignorar_checkpoint,
        )
    except RuntimeError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
