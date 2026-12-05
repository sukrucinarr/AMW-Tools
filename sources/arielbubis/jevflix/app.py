"""Jevflix - local demo UI, one-shot movie recommender.

    streamlit run app.py
"""

from __future__ import annotations

from collections import Counter

import streamlit as st

from main import build_controller
from movie_rec.agent_controller import AgentController, Recommendation, UserConstraints
from movie_rec.config import get_settings

st.set_page_config(page_title="Jevflix", page_icon="🎬", layout="centered", initial_sidebar_state="collapsed")

EXAMPLES = [
    "Something short and funny to relax with after a long day",
    "Mind-bending sci-fi thriller with a crazy plot twist",
    "That movie where a guy realizes his entire life is a reality show",
    "Tense survival story, under two hours and not too gory",
    "Fun 90s action comedy with great lead chemistry",
    "An iconic mob drama with an incredible soundtrack",
]
RUNTIME_OPTIONS = {"Any": None, "≤ 90 min": 90, "≤ 2 h": 120, "≤ 2.5 h": 150}
RATING_OPTIONS = {"Any": None, "6+": 6.0, "7+": 7.0, "8+": 8.0}

st.markdown(
    """
    <style>
      .stApp { background: radial-gradient(ellipse 60% 45% at 50% 25%, #101a3a 0%, #0b0e14 70%); }
      p.brand { text-align:center; color:#7f8fff; font-weight:600; letter-spacing:0.18em; text-transform:uppercase; font-size:0.8rem; margin: 1.4rem 0 0; }
      h1.hero { text-align:center; font-weight:400; font-size:2.4rem; margin: 0.3rem 0 0.2rem; color:#e8eaf0; }
      p.sub { text-align:center; color:#8b93a7; margin-bottom:0.8rem; }
      .movie-title { font-size:1.6rem; font-weight:600; margin:0; }
      .movie-meta { color:#8b93a7; font-size:0.9rem; margin: 0.15rem 0 0.7rem; }
      .badge { display:inline-block; padding:0.15rem 0.6rem; border-radius:999px; font-size:0.75rem; font-weight:600; margin-bottom:0.5rem; }
      .badge-fast { background:#173c2b; color:#7fe0a8; }
      .badge-slow { background:#3d3416; color:#f2cf6b; }
      .badge-none { background:#3d1a1a; color:#f28b8b; }
      .how { color:#aeb4c4; font-size:0.9rem; line-height:1.55; }
      .how code { background:#151a26; padding:0.05rem 0.35rem; border-radius:4px; font-size:0.82rem; }
      .result { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 1rem 1.2rem; margin-top: 1rem; }
      .request { color:#8b93a7; font-size:0.85rem; margin-bottom:0.4rem; }
      div[data-testid="stExpander"] details { border-color: rgba(255,255,255,0.08); }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource(show_spinner="Warming up the catalog...")
def get_controller() -> AgentController:
    return build_controller()


@st.cache_data
def top_genres(n: int = 10) -> list[str]:
    counts = Counter(g for m in get_controller().index.movies for g in m.genres)
    return [g for g, _ in counts.most_common(n)]


@st.cache_data
def title_options() -> dict[str, int]:
    """'Title (year)' -> movie_id, popular first so the picker's top entries are recognisable."""
    movies = sorted(get_controller().index.movies, key=lambda m: -(m.vote_count or 0))
    out: dict[str, int] = {}
    for m in movies:
        label = f"{m.title} ({m.release_year})" if m.release_year else m.title
        out.setdefault(label, m.movie_id)
    return out


def ids_for_titles(titles: list[str]) -> list[int]:
    idx = get_controller().index
    return [m.movie_id for t in titles if (m := idx.find_by_title(t))]


controller = get_controller()
settings = get_settings()

for key, default in (("result", None), ("pending_example", None)):
    st.session_state.setdefault(key, default)

# An example click lands here on the *next* run, before the text field is created, so we may set its value.
if st.session_state.pending_example:
    st.session_state["query"] = st.session_state.pending_example
    st.session_state.pending_example = None
    st.session_state["run_example"] = True


# ---------------------------------------------------------------- rendering helpers
def criteria_label(uc: UserConstraints) -> str:
    bits = []
    if uc.max_runtime:
        bits.append(f"≤ {uc.max_runtime} min")
    if uc.avoid_graphic:
        bits.append("no gore")
    if uc.genres:
        bits.append(", ".join(uc.genres))
    if uc.min_rating:
        bits.append(f"rated {uc.min_rating:g}+")
    return " · ".join(bits)


def render_answer(rec: Recommendation) -> None:
    kind, text = {
        "fast": ("badge-fast", "Best fit" if rec.liked_titles else "Confident pick"),
        "system2": ("badge-slow", "Needs a bit more"),
        "none": ("badge-none", "No match"),
    }[rec.path]
    st.markdown(f'<span class="badge {kind}">{text} · {rec.confidence:.0%}</span>', unsafe_allow_html=True)

    if rec.movie:
        m = rec.movie
        year = f" ({m.release_year})" if m.release_year else ""
        meta = " · ".join(
            x for x in [
                ", ".join(m.genres[:3]),
                f"{m.runtime} min" if m.runtime else "",
                f"⭐ {m.vote_average:.1f}" if m.vote_average else "",
                f"dir. {m.director}" if m.director else "",
            ] if x
        )
        st.markdown(f'<p class="movie-title">{m.title}{year}</p><p class="movie-meta">{meta}</p>', unsafe_allow_html=True)
        st.write(rec.message)
        if m.top_cast:
            st.caption("Starring " + ", ".join(m.top_cast))
    else:
        st.write(rec.message)

    with st.expander("Runners-up & decision trace"):
        if rec.shortlist:
            for title, p in rec.shortlist:
                if rec.movie and title == rec.movie.title:
                    continue
                st.progress(min(1.0, p), text=f"{title} — {p:.0%}")
        c = rec.constraints
        applied = [
            f"max runtime {c.max_runtime} min" if c.max_runtime else "any length",
            "no graphic content" if c.avoid_graphic else "graphic content ok",
            "genres: " + ", ".join(c.genres) if c.genres else "any genre",
            f"rating ≥ {c.min_rating:g}" if c.min_rating else "any rating",
        ]
        st.markdown("**Constraints applied** — " + " · ".join(applied))
        t = rec.timings
        st.caption(
            f"{rec.candidates_retrieved} retrieved → {rec.candidates_after_filter} after constraints → 1 pick · "
            f"retrieval {t.retrieval_ms:.0f} ms · Jev {t.jev_constraints_ms + t.jev_recommendation_ms:.0f} ms · "
            f"total {t.total_ms:.0f} ms"
        )


# ---------------------------------------------------------------- header + how it works
st.markdown('<p class="brand">🎬 Jevflix</p>', unsafe_allow_html=True)
st.markdown('<h1 class="hero">What do you feel like watching?</h1>', unsafe_allow_html=True)
st.markdown('<p class="sub">Describe it in your own words, or start from films you already love. Jev picks, you watch.</p>', unsafe_allow_html=True)

with st.expander("How it works", expanded=False):
    st.markdown(
        f"""
        <div class="how">
        A two-stage <b>retrieve → judge</b> recommender over the <b>TMDB 5000</b> catalog (4,803 films with cast, crew and keywords).
        <br><br>
        <b>1. Hybrid retrieval</b> — each film is one text string (title, genres, overview, keywords, top cast, director)
        embedded with <code>{settings.embedding_model.split('/')[-1]}</code> (SentenceTransformers) into a
        <code>faiss.IndexFlatIP</code> for cosine k-NN, plus an Okapi <b>BM25</b> inverted index for exact-term matches.
        The two rankings are merged with <b>Reciprocal Rank Fusion</b>. Top-{settings.retrieval_k} candidates in ~15 ms.
        In "films I like" mode the query vector is the centroid of the chosen films' embeddings and the chosen films are excluded.
        <br><br>
        <b>2. Constraint parsing</b> — <b>TypeSafe Jev</b> (<code>{settings.jev_model}</code>), a System One model that answers
        typed questions with calibrated probabilities, reads the request: a <code>Choice</code> over runtime buckets,
        a <code>Noul</code> (yes/no) for "avoid graphic content", a <code>Noul</code> for "is this specific enough".
        Runs in parallel with retrieval. Your explicit criteria override it. Hard filters are applied in code.
        <br><br>
        <b>3. Decision</b> — one Jev <code>Choice</code> over the surviving candidates (≤ 250 options, each described by
        title, year, genres, runtime, rating, cast, director, keywords and a short overview — the judge sees the same
        evidence the retriever matched on) returns a full probability distribution and a confidence. ≥ {settings.confidence_threshold:.0%} confidence → fast path.
        Below that → System 2: an LLM reasons over the top-5 and either picks or asks one clarifying question.
        The explanation text is LLM-generated from the chosen film's metadata only, so it cannot invent plot or cast.
        <br><br>
        <b>Why Jev</b> — on 24 natural-language test queries, retrieval alone picked the right film 46% of the time;
        retrieval + Jev picked it 96% of the time with zero constraint violations, at ~0.7 s end-to-end.
        </div>
        """,
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------- mode + criteria
mode = st.radio("Mode", ["Describe it", "Films I like"], horizontal=True, label_visibility="collapsed", key="mode")

with st.expander("Criteria (optional)", expanded=False):
    c1, c2 = st.columns(2)
    runtime_choice = c1.radio("Length", list(RUNTIME_OPTIONS), horizontal=True, key="runtime")
    rating_choice = c2.radio("Rating", list(RATING_OPTIONS), horizontal=True, key="rating")
    genre_choice = st.multiselect("Genres (any of)", top_genres(), key="genres", placeholder="Any genre")
    no_gore = st.toggle("Nothing gory or disturbing", key="no_gore")

user_constraints = UserConstraints(
    max_runtime=RUNTIME_OPTIONS[runtime_choice],
    min_rating=RATING_OPTIONS[rating_choice],
    genres=list(genre_choice),
    avoid_graphic=True if no_gore else None,
)
active = criteria_label(user_constraints)
if active:
    st.caption("Active criteria: " + active)

# ---------------------------------------------------------------- inputs per mode
note = ""
seed_titles: list[str] = []
run = False

if mode == "Describe it":
    note = st.text_area(
        "Describe it",
        key="query",
        placeholder="e.g. mind-bending thriller about a crew who break into people's dreams, under two and a half hours",
        height=90,
        label_visibility="collapsed",
    ).strip()
    go = st.button("Recommend", type="primary", disabled=not note, use_container_width=True, key="go_text")
    run = go or st.session_state.pop("run_example", False)

    st.markdown("**Try one of these**")
    for ex in EXAMPLES:
        if st.button(f"↪  {ex}", key=f"ex_{ex}", use_container_width=True):
            st.session_state.pending_example = ex
            st.rerun()
else:
    picks = st.multiselect(
        "Films you love",
        list(title_options()),
        key="liked",
        placeholder="Start typing a title... (up to 8)",
        max_selections=8,
        label_visibility="collapsed",
    )
    note = st.text_input(
        "Anything else?",
        key="like_note",
        placeholder="Optional: 'something lighter', 'under two hours'...",
        label_visibility="collapsed",
    ).strip()
    run = st.button("Recommend", type="primary", disabled=not picks, use_container_width=True, key="go_likes")
    seed_titles = [t.rsplit(" (", 1)[0] for t in picks]

# ---------------------------------------------------------------- run
if run and (note or seed_titles):
    seeds = ids_for_titles(seed_titles)
    shown = ("Because I like " + ", ".join(seed_titles) + (f" — {note}" if note else "")) if seeds else note
    with st.spinner("Thinking..."):
        try:
            rec = (
                controller.recommend_from_likes(seeds, extra_text=note, user_constraints=user_constraints)
                if seeds
                else controller.recommend(note, user_constraints)
            )
        except Exception as e:
            st.error(f"Something went wrong: {type(e).__name__}. Try again in a moment.")
            st.stop()
    st.session_state.result = {"shown": shown, "criteria": active, "rec": rec}

# ---------------------------------------------------------------- result (latest only)
res = st.session_state.result
if res:
    st.markdown('<div class="result">', unsafe_allow_html=True)
    req = res["shown"] + (f"  ·  {res['criteria']}" if res["criteria"] else "")
    st.markdown(f'<p class="request">{req}</p>', unsafe_allow_html=True)
    render_answer(res["rec"])
    st.markdown("</div>", unsafe_allow_html=True)
