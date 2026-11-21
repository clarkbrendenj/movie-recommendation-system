# Midnight Theater

A movie and TV recommendation app built from reproducible machine learning
experiments. Rate what you have watched, save a watchlist, and find something
to watch with friends.

**[Open Midnight Theater](https://midnight-theater.clarkbrendenj.workers.dev)**
— Cloudflare Access sign-in required.

The project connects the full workflow: data preparation, chronological offline
evaluation, model export, and a working web app with accounts and persistent
ratings. Recommendations run from sparse features in JavaScript; production
does not require Python or an LLM API.

## The app

- Separate movie and whole-series recommendations, with 6,818 film candidates
  and 1,715 series candidates.
- Ratings from 1-10 in tenths, Favorites, watched status, and dedicated rating queues.
- Private watchlists and shared **Together** lists for accepted friends.
- Poster and compact table views, sorting, filtering, and optional richer artwork.
- App-owned accounts and private data stored in Cloudflare D1.

## What the experiments show

The final frozen comparison in [notebook 21](notebooks/21_final_model_evaluation.ipynb):

| Dataset | Model | Users | Recall@10 |
| --- | --- | ---: | ---: |
| MovieLens | App's CF + plots + cast + IMDb hybrid | 592 | 0.058387 |
| MovieLens | EASE, regularization 50 | 592 | 0.066070 |
| FilmAffinity | App's series-only 25/75 policy | 1,140 | 0.106626 |
| FilmAffinity | CF without item normalization, selected on validation | 1,140 | 0.106082 |

EASE did better than the movie hybrid in this comparison; they had effectively
tied on validation. The TV candidate's validation gain did not carry through
to reserved feedback, so it was not promoted. The app's model assets remain
frozen. MovieLens test feedback was already disclosed in notebook 07; its new
comparison is a frozen follow-up, not a claim of an untouched project holdout.
These datasets' absolute scores are not comparable.

LLM reranking and direct generation also lost to EASE in the separate 100-user
validation pilots. Negative findings are retained alongside successful baselines.

TV recommendations use a separate FilmAffinity model: **25% personal scoring
and 75% training popularity**, with a popularity fallback for empty profiles.
The validation study in notebook 20 found broader catalog coverage with EASE
and CF alternatives, while exposing uncertainty in their recall differences:

![TV validation comparison showing uncertain recall differences and broader catalog coverage for CF and EASE](docs/images/tv-validation.svg)

See the [research guide](docs/experiments.md) for notebook links, reproduction,
negative results, and evaluation limits.

## Run locally

Install **Node.js 22.13+**, then run from the repository root:

```powershell
cd web
npm ci --include=dev --include=optional
npm run build
npm run db:migrate
npm run dev
```

Open **http://127.0.0.1:5173** and create a local account. The included model
assets let you explore the app without downloading the research datasets or
configuring an API key. See [app setup](web/README.md) for checks and
[Cloudflare deployment](web/INDEPENDENT-HOSTING.md) for hosting.

## Architecture

```mermaid
flowchart LR
    Data[MovieLens, IMDb, FilmAffinity] --> Research[Python notebooks and evaluation]
    Research --> Export[Verified sparse model export]
    Export --> App[React app and Worker APIs]
    App <--> DB[(Cloudflare D1)]
```

| Location | Contents |
| --- | --- |
| [notebooks/](notebooks/) | Data exploration, model comparisons, and recorded findings |
| [scripts/](scripts/) | Data preparation, experiment runners, and model exporters |
| [tests/](tests/) | Python checks for experiments, data handling, and exports |
| [web/](web/) | React interface, Worker APIs, model assets, and JavaScript checks |
| [docs/](docs/) | Research reproduction and detailed app behavior |

## Checks

```powershell
# From web/
npm test
npm run typecheck
npm run lint
npm run build

# From the repository root, using the research environment
python -m unittest discover -s tests -v
```

Research uses Python 3.14 and the pinned [requirements](requirements.txt).
Instructions for creating the environment and obtaining data are in the
[research guide](docs/experiments.md#environment).

The [CI workflow](.github/workflows/ci.yml) checks Python, JavaScript,
TypeScript, lint, the production build, and app flows against a fresh local
database on pushes and pull requests.
Deployment is a separate manual workflow.

## Data and limitations

The catalogs are frozen research snapshots. MovieLens and FilmAffinity IDs
stay separate, so movie ratings do not currently personalize TV picks. Known
season and episode entries are filtered; remaining FilmAffinity title-unit
labels are provisional. Offline recall describes recorded feedback, not a
guarantee of what a new user will enjoy.

Dataset and artwork rights remain with their sources. MovieLens, IMDb,
FilmAffinity, CMU, TVmaze, and optional TMDB attribution and use conditions are
documented in the [research guide](docs/experiments.md#data) and
[app guide](docs/app-guide.md#display-metadata-and-artwork).
