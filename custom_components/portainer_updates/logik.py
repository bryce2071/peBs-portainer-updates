"""Reine Logik von peBs Portainer-Updates – ohne Home Assistant, damit sie sich direkt testen lässt.

- Image-Angaben zerlegen (Registry, Repository, Tag, Digest)
- Versionen erkennen, vereinheitlichen und vergleichen
- installierte Version und GitHub-Repo eines Containers ermitteln
- Container aus Portainer zu Apps zusammenfassen: je Stack eine App, Datenbanken & Co. laufen als Begleiter mit
- Antworten von GitHub auswerten
- Hinweise und Update-Anleitung je App erzeugen
"""

from __future__ import annotations

from functools import cmp_to_key
import json
import re
from typing import Any

STANDARD_REGISTRY = "docker.io"
MAX_NOTIZEN = 30000  # Zeichen der Release-Notes, die übernommen werden

_VERSION = re.compile(r"^[vV]?(\d+(?:\.\d+)+)(?:([-+])([0-9A-Za-z.\-+]+))?$")
_GITHUB = re.compile(r"github\.com[/:]([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+?)(?:\.git)?(?=[/#?]|$)")
_REPO = re.compile(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$")

VERSIONS_LABELS = ("org.opencontainers.image.version", "org.label-schema.version")
QUELL_LABELS = (
    "org.opencontainers.image.source",
    "org.label-schema.vcs-url",
    "org.opencontainers.image.url",
    "org.label-schema.url",
)
LABEL_PROJEKT = "com.docker.compose.project"
LABEL_DIENST = "com.docker.compose.service"

# Images ohne GitHub-Angabe in den Labels: Repository (wie im Image, klein geschrieben) → GitHub-Repo
BEKANNTE_REPOS = {
    "freikin/dawarich": "Freika/dawarich",
    "freshrss/freshrss": "FreshRSS/FreshRSS",
    "portainer/portainer-ce": "portainer/portainer",
    "portainer/portainer-ee": "portainer/portainer",
    "portainer/agent": "portainer/agent",
    "paperlessngx/paperless-ngx": "paperless-ngx/paperless-ngx",
    "hkotel/mealie": "mealie-recipes/mealie",
    "jellyfin/jellyfin": "jellyfin/jellyfin",
    "louislam/uptime-kuma": "louislam/uptime-kuma",
    "vaultwarden/server": "dani-garcia/vaultwarden",
    "homeassistant/home-assistant": "home-assistant/core",
    "nodered/node-red": "node-red/node-red",
    "adguard/adguardhome": "AdguardTeam/AdGuardHome",
    "pihole/pihole": "pi-hole/docker-pi-hole",
    "grafana/grafana": "grafana/grafana",
    "library/traefik": "traefik/traefik",
    "containrrr/watchtower": "containrrr/watchtower",
    "esphome/esphome": "esphome/esphome",
    "koenkk/zigbee2mqtt": "Koenkk/zigbee2mqtt",
    "stirlingtools/stirling-pdf": "Stirling-Tools/Stirling-PDF",
    "searxng/searxng": "searxng/searxng",
    "jc21/nginx-proxy-manager": "NginxProxyManager/nginx-proxy-manager",
}

# Anzeigenamen bekannter Apps (GitHub-Repo, klein geschrieben)
NAMEN = {
    "paperless-ngx/paperless-ngx": "Paperless-ngx",
    "mealie-recipes/mealie": "Mealie",
    "freika/dawarich": "Dawarich",
    "freshrss/freshrss": "FreshRSS",
    "portainer/portainer": "Portainer",
    "portainer/agent": "Portainer Agent",
    "immich-app/immich": "Immich",
    "jellyfin/jellyfin": "Jellyfin",
    "louislam/uptime-kuma": "Uptime Kuma",
    "dani-garcia/vaultwarden": "Vaultwarden",
    "home-assistant/core": "Home Assistant",
    "node-red/node-red": "Node-RED",
    "adguardteam/adguardhome": "AdGuard Home",
    "pi-hole/docker-pi-hole": "Pi-hole",
    "stirling-tools/stirling-pdf": "Stirling-PDF",
    "nginxproxymanager/nginx-proxy-manager": "Nginx Proxy Manager",
    "nextcloud/server": "Nextcloud",
}

# Schreibweise der Image-Tags, wenn sie von den GitHub-Tags abweicht (GitHub „v3.5.1“, Image „3.5.1“)
TAG_STIL = {"paperless-ngx/paperless-ngx": "ohne_v"}

# Feste Hinweise zu einzelnen Apps (GitHub-Repo, klein geschrieben)
APP_TIPPS = {
    "paperless-ngx/paperless-ngx": "Das Image-Tag steht ohne „v“, also z. B. 3.5.2 statt v3.5.2.",
    "portainer/portainer": (
        "„Update starten“ nutzt Portainers offiziellen Updater (portainer/portainer-updater): er übernimmt alle "
        "Einstellungen des Containers und startet bei einem Fehler wieder die alte Version."
    ),
}

# Begleiter (Datenbanken, Caches, Hilfsdienste): bekommen keine eigene App
HELFER = {
    "postgres",
    "postgis",
    "pgvector",
    "pgvecto-rs",
    "postgresql",
    "timescaledb",
    "mariadb",
    "mysql",
    "redis",
    "valkey",
    "keydb",
    "dragonfly",
    "mongo",
    "mongodb",
    "memcached",
    "rabbitmq",
    "gotenberg",
    "tika",
    "elasticsearch",
    "meilisearch",
}
# Bei diesen Begleitern reicht die Hauptversion als festes Tag (z. B. postgres:16)
DATENBANKEN = {
    "postgres",
    "postgis",
    "pgvector",
    "pgvecto-rs",
    "postgresql",
    "timescaledb",
    "mariadb",
    "mysql",
    "mongo",
}

BEWEGLICHE_TAGS = {"latest", "stable", "release", "main", "master", "nightly", "dev", "edge", "beta", "rc"}


# ---------------------------------------------------------------- Versionen


def version_teile(text: Any) -> tuple[tuple[int, ...], str | None] | None:
    """'v3.5.1' → ((3, 5, 1), None), '3.6.0-beta.1' → ((3, 6, 0), 'beta.1'); keine Version → None.

    Der zweite Wert ist der Vorabversions-Zusatz (nach „-“); Build-Angaben nach „+“ zählen nicht.
    """
    if text is None:
        return None
    treffer = _VERSION.match(str(text).strip())
    if not treffer:
        return None
    zahlen = tuple(int(t) for t in treffer.group(1).split("."))
    vorab = treffer.group(3) if treffer.group(2) == "-" else None
    return zahlen, vorab


def version_normal(text: Any) -> str | None:
    """Einheitliche Schreibweise ohne führendes v: 'v3.5.1' → '3.5.1', '3.6.0-beta.1' bleibt; sonst None."""
    teile = version_teile(text)
    if teile is None:
        return None
    zahlen, vorab = teile
    return ".".join(str(z) for z in zahlen) + (f"-{vorab}" if vorab else "")


def ist_vorabversion(text: Any) -> bool:
    teile = version_teile(text)
    return bool(teile and teile[1])


def ist_neuer(neu: Any, alt: Any) -> bool:
    """True, wenn ``neu`` eine höhere Version ist als ``alt``. Nicht vergleichbar → False."""
    a = version_teile(neu)
    b = version_teile(alt)
    if a is None or b is None:
        return False
    laenge = max(len(a[0]), len(b[0]))
    za = a[0] + (0,) * (laenge - len(a[0]))
    zb = b[0] + (0,) * (laenge - len(b[0]))
    if za != zb:
        return za > zb
    if a[1] == b[1]:
        return False
    if a[1] is None:  # endgültige Version nach Vorabversion
        return True
    if b[1] is None:
        return False
    return _vorab_schluessel(a[1]) > _vorab_schluessel(b[1])


def _vorab_schluessel(text: str) -> tuple[tuple[int, int | str], ...]:
    """Zusatz in Zahlen und Buchstaben zerlegen, damit z. B. „ls1000“ nach „ls999“ kommt."""
    return tuple((1, int(t)) if t.isdigit() else (0, t.lower()) for t in re.findall(r"\d+|[A-Za-z]+", text))


# ---------------------------------------------------------------- Images


def image_zerlegen(image: Any) -> dict[str, str | None]:
    """'ghcr.io/paperless-ngx/paperless-ngx:3.5.1' → Registry, Repository, Tag, Digest.

    Ohne Tag gilt „latest“. Ein Doppelpunkt vor dem letzten „/“ gehört zur Registry (Port), nicht zum Tag.
    Steht nur eine Image-ID da („sha256:…“), ist nichts bekannt.
    """
    original = str(image or "").strip()
    text = original
    digest = None
    if "@" in text:
        text, digest = text.split("@", 1)
    if not text or text.startswith("sha256:"):
        return {"registry": None, "repository": None, "tag": None, "digest": digest or text or None, "basis": None}
    tag = None
    if text.rfind(":") > text.rfind("/"):
        text, tag = text.rsplit(":", 1)
    basis = text
    teile = text.split("/")
    if len(teile) > 1 and ("." in teile[0] or ":" in teile[0] or teile[0] == "localhost"):
        registry, pfad = teile[0].lower(), "/".join(teile[1:])
    else:
        registry, pfad = STANDARD_REGISTRY, text
    if registry in ("docker.io", "index.docker.io", "registry-1.docker.io"):
        registry = STANDARD_REGISTRY
        if "/" not in pfad:
            pfad = "library/" + pfad
    if tag is None and digest is None:
        tag = "latest"
    return {"registry": registry, "repository": pfad.lower(), "tag": tag, "digest": digest, "basis": basis}


def kurzname(bild: dict[str, str | None]) -> str:
    """Letzter Teil des Repositorys: 'library/postgres' → 'postgres'."""
    return (bild.get("repository") or "").rsplit("/", 1)[-1]


def ist_helfer(bild: dict[str, str | None]) -> bool:
    return kurzname(bild) in HELFER


def ist_festes_tag(tag: Any) -> bool:
    """Ein Tag mit vollständiger Versionsnummer (mindestens drei Stellen), z. B. 3.5.1 oder v3.31.0."""
    teile = version_teile(tag)
    return bool(teile and len(teile[0]) >= 3)


def ist_bewegliches_tag(tag: Any) -> bool:
    """latest, stable … – ein Re-pull kann jederzeit eine neue Version bringen."""
    return tag is None or str(tag).lower() in BEWEGLICHE_TAGS


def installierte_version(tag: Any, labels: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """Version, die im Container läuft, und woher sie stammt ("tag" oder "label").

    Ein vollständiges Versions-Tag gilt zuerst. Sonst (latest, Hauptversion „3“ …) die Version aus den Labels des
    Images; ein zweistelliges Tag wie „2.20“ nur, wenn dort nichts steht.
    """
    if ist_festes_tag(tag):
        return version_normal(tag), "tag"
    for schluessel in VERSIONS_LABELS:
        version = version_normal((labels or {}).get(schluessel))
        if version:
            return version, "label"
    if version_teile(tag) is not None:
        return version_normal(tag), "tag"
    return None, None


def repo_normal(text: Any) -> str | None:
    """'owner/repo', eine GitHub-Adresse oder '' → 'owner/repo' bzw. None."""
    wert = str(text or "").strip()
    if not wert:
        return None
    treffer = _GITHUB.search(wert)
    if treffer:
        return f"{treffer.group(1)}/{treffer.group(2)}"
    wert = wert.strip("/")
    if wert.endswith(".git"):
        wert = wert[:-4]
    return wert if _REPO.match(wert) else None


def github_repo(bild: dict[str, str | None], labels: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """GitHub-Repo eines Images und woher es stammt ("label", "tabelle", "ghcr")."""
    for schluessel in QUELL_LABELS:
        treffer = _GITHUB.search(str((labels or {}).get(schluessel) or ""))
        if treffer:
            return f"{treffer.group(1)}/{treffer.group(2)}", "label"
    repository = bild.get("repository") or ""
    if repository in BEKANNTE_REPOS:
        return BEKANNTE_REPOS[repository], "tabelle"
    if bild.get("registry") == "ghcr.io":
        teile = repository.split("/")
        if len(teile) >= 2:
            return f"{teile[0]}/{teile[1]}", "ghcr"
    return None, None


def anzeigename(repo: str | None, rohname: str) -> str:
    """Name der App: bekannte Repos aus der Tabelle, sonst der Repo-Name (bei linuxserver ohne „docker-“)."""
    if repo and repo.lower() in NAMEN:
        return NAMEN[repo.lower()]
    name = repo.split("/", 1)[1] if repo else rohname
    if repo and repo.lower().startswith("linuxserver/docker-"):
        name = name[len("docker-") :]
    bekannt = {r.split("/", 1)[1]: n for r, n in NAMEN.items()}
    if name.lower() in bekannt:
        return bekannt[name.lower()]
    return name[:1].upper() + name[1:] if name else "App"


PORTAINER_IMAGES = {"portainer/portainer-ce", "portainer/portainer-ee"}


def portainer_version_einsetzen(apps: dict[str, dict[str, Any]], version: Any) -> None:
    """Portainer selbst verrät seine Version über die API – auch wenn das Image nur „latest“ heißt."""
    normal = version_normal(version)
    if not normal:
        return
    for app in apps.values():
        repository = image_zerlegen(app.get("image")).get("repository")
        if repository in PORTAINER_IMAGES and not app.get("installiert"):
            app["installiert"] = normal
            app["installiert_quelle"] = "portainer"


def slug(text: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_") or "app"


def neues_tag(alter_tag: str | None, version: str, github_tag: str | None, repo: str | None) -> str:
    """Tag der neuen Version in der Schreibweise, die im Stack schon steht (mit oder ohne „v“).

    Ohne festes Tag im Stack: Schreibweise aus der Tabelle, sonst wie das Tag auf GitHub.
    """
    if alter_tag and version_teile(alter_tag) is not None:
        return ("v" if alter_tag[:1] in ("v", "V") else "") + version
    stil = TAG_STIL.get((repo or "").lower())
    if stil == "ohne_v":
        return version
    if stil == "mit_v":
        return "v" + version
    if github_tag and github_tag[:1] in ("v", "V"):
        return "v" + version
    return version


# ---------------------------------------------------------------- Apps aus Portainer


def _container_eintrag(umgebung: dict[str, Any], daten: dict[str, Any]) -> dict[str, Any]:
    labels = daten.get("Labels") or {}
    namen = daten.get("Names") or []
    name = str(namen[0]).lstrip("/") if namen else str(daten.get("Id") or "?")[:12]
    image = str(daten.get("Image") or "")
    bild = image_zerlegen(image)
    repo, repo_quelle = github_repo(bild, labels)
    installiert, quelle = installierte_version(bild.get("tag"), labels)
    return {
        "name": name,
        "cid": daten.get("Id"),
        "image": image,
        "bild": bild,
        "labels": labels,
        "zustand": daten.get("State"),
        "status": daten.get("Status"),
        "dienst": labels.get(LABEL_DIENST),
        "projekt": labels.get(LABEL_PROJEKT),
        "umgebung_id": umgebung.get("id"),
        "umgebung": umgebung.get("name"),
        "repo": repo,
        "repo_quelle": repo_quelle,
        "installiert": installiert,
        "installiert_quelle": quelle,
        "helfer": ist_helfer(bild),
    }


def _bevorzugt(kandidaten: list[dict[str, Any]], projekt: str | None) -> dict[str, Any]:
    """Haupt-Container: zuerst einer mit GitHub-Repo, dann einer, der nach App klingt, sonst der erste nach Namen."""

    def rang(c: dict[str, Any]) -> tuple[int, int, str]:
        dienst = str(c.get("dienst") or c["name"]).lower()
        klingt_nach_app = dienst.endswith(("app", "web", "webserver", "server")) or dienst == str(projekt).lower()
        return (0 if c.get("repo") else 1, 0 if klingt_nach_app else 1, c["name"])

    return sorted(kandidaten, key=rang)[0]


def gestoppte_behalten(
    apps: dict[str, dict[str, Any]],
    vorher: dict[str, dict[str, Any]],
    stack_ids: dict[tuple[Any, str], int],
    laufende: set[str] | None = None,
) -> None:
    """Gestoppte Stacks (Portainer entfernt beim Stoppen die Container) und Apps mitten im Update behalten.

    Sonst würde die App samt Gerät verschwinden, solange der Stack gestoppt ist.
    """
    for app_id, alt in vorher.items():
        if app_id in apps:
            continue
        stack_da = alt.get("art") == "stack" and (alt.get("umgebung_id"), str(alt.get("stack"))) in stack_ids
        if stack_da or app_id in (laufende or set()):
            kopie = {k: v for k, v in alt.items() if k in _APP_GRUNDDATEN}
            kopie.update(zustand="gestoppt", status="Stack gestoppt")
            apps[app_id] = kopie


def _gruppen(
    container: list[dict[str, Any]], weglassen: Any = None
) -> dict[str, list[dict[str, Any]]]:
    """Container je App: je Compose-Stack eine Gruppe, sonst je Container eine (nach Namen sortiert).

    Die Kennung ist bei apps_bilden und einheiten_bilden dieselbe (Umgebung + Stack bzw. Container).
    """
    gruppen: dict[str, list[dict[str, Any]]] = {}
    for eintrag in container:
        c = _container_eintrag(eintrag.get("umgebung") or {}, eintrag.get("daten") or {})
        if weglassen is not None and weglassen(c):
            continue
        schluessel = c["projekt"] or c["name"]
        gruppen.setdefault(slug(f"{c['umgebung_id']}_{schluessel}"), []).append(c)
    for mitglieder in gruppen.values():
        mitglieder.sort(key=lambda c: c["name"])
    return gruppen


def _haupt(mitglieder: list[dict[str, Any]], opt: dict[str, Any]) -> dict[str, Any]:
    """Haupt-Container: aus den Optionen, sonst der beste Kandidat ohne Datenbank & Co."""
    kandidaten = [c for c in mitglieder if not c["helfer"]] or mitglieder
    gewaehlt = next((c for c in mitglieder if c["name"] == opt.get("haupt")), None)
    return gewaehlt or _bevorzugt(kandidaten, mitglieder[0]["projekt"])


def _app_name(haupt: dict[str, Any], opt: dict[str, Any], projekt: str | None, repo: str | None) -> str:
    return str(opt.get("name") or "").strip() or anzeigename(repo, projekt or haupt["name"])


def nie_gestartet_ohne_stack(c: dict[str, Any]) -> bool:
    """Container ohne Stack, der nie lief (Zustand „created“) – keine App, sondern ein Hilfs-Container.

    So einer entsteht z. B., wenn man kurz in ein Volume schauen will (``docker create`` mit dem Image einer App).
    Er trägt das Image der App und erschiene sonst als zweite App gleichen Namens. Container eines Stacks zählen
    weiter (beim Anlegen eines Stacks sind sie kurz „created“), ebenso gestoppte Container („exited“) – die liefen
    schon einmal.
    """
    return not c.get("projekt") and c.get("zustand") == "created"


def apps_bilden(
    container: list[dict[str, Any]], optionen: dict[str, dict[str, Any]] | None = None
) -> dict[str, dict[str, Any]]:
    """Container aus Portainer → Apps (je Compose-Stack eine, sonst je Container eine).

    Container ohne Stack, die nie gestartet wurden, sind keine App (siehe ``nie_gestartet_ohne_stack``).

    ``container``: [{"umgebung": {"id", "name"}, "daten": <Eintrag aus /docker/containers/json>}, …]
    ``optionen``: je App-ID {"repo", "haupt", "name", "aus", "hinweis"} aus den Optionen der Integration.
    """
    optionen = optionen or {}
    apps: dict[str, dict[str, Any]] = {}
    for app_id, mitglieder in _gruppen(container, nie_gestartet_ohne_stack).items():
        opt = optionen.get(app_id) or {}
        projekt = mitglieder[0]["projekt"]
        haupt = _haupt(mitglieder, opt)
        repo, repo_quelle = haupt["repo"], haupt["repo_quelle"]
        eigenes_repo = repo_normal(opt.get("repo"))
        if eigenes_repo:
            repo, repo_quelle = eigenes_repo, "option"
        bild = haupt["bild"]
        apps[app_id] = {
            "id": app_id,
            "art": "stack" if projekt else "container",
            "stack": projekt,
            "umgebung_id": haupt["umgebung_id"],
            "umgebung": haupt["umgebung"],
            "name": _app_name(haupt, opt, projekt, repo),
            "container": haupt["name"],
            "container_namen": [c["name"] for c in mitglieder],
            "dienst": haupt["dienst"],
            "zustand": haupt["zustand"],
            "status": haupt["status"],
            "image": haupt["image"],
            "image_name": bild.get("basis") or haupt["image"],
            "tag": bild.get("tag"),
            "fest": ist_festes_tag(bild.get("tag")),
            "beweglich": bild.get("repository") is not None and ist_bewegliches_tag(bild.get("tag")),
            "installiert": haupt["installiert"],
            "installiert_quelle": haupt["installiert_quelle"],
            "repo": repo,
            "repo_quelle": repo_quelle,
            "weitere": [
                {
                    "name": c["name"],
                    "image": c["image"],
                    "zustand": c["zustand"],
                    "datenbank": kurzname(c["bild"]) in DATENBANKEN,
                    "beweglich": ist_bewegliches_tag(c["bild"].get("tag")),
                }
                for c in mitglieder
                if c is not haupt
            ],
            "hinweis": str(opt.get("hinweis") or "").strip(),
            "ausgeblendet": bool(opt.get("aus")),
        }
    return apps


# Felder aus apps_bilden – alles andere wird bei jedem Abgleich neu berechnet
_APP_GRUNDDATEN = frozenset(
    {
        "id",
        "art",
        "stack",
        "umgebung_id",
        "umgebung",
        "name",
        "container",
        "container_namen",
        "dienst",
        "zustand",
        "status",
        "image",
        "image_name",
        "tag",
        "fest",
        "beweglich",
        "installiert",
        "installiert_quelle",
        "repo",
        "repo_quelle",
        "weitere",
        "hinweis",
        "ausgeblendet",
    }
)


# ---------------------------------------------------------------- GitHub


def release_auswerten(daten: Any) -> dict[str, Any] | None:
    """Antwort von /releases/latest → {tag, version, name, url, veroeffentlicht, notizen}; ohne Versionsnummer None."""
    if not isinstance(daten, dict) or daten.get("draft"):
        return None
    tag = daten.get("tag_name")
    version = version_normal(tag)
    if version is None:
        return None
    return {
        "tag": str(tag),
        "version": version,
        "name": str(daten.get("name") or tag),
        "url": daten.get("html_url"),
        "veroeffentlicht": daten.get("published_at"),
        "notizen": str(daten.get("body") or "")[:MAX_NOTIZEN],
        "vorab": bool(daten.get("prerelease")),
    }


def tags_auswerten(daten: Any, repo: str) -> dict[str, Any] | None:
    """Ohne Releases: das höchste Versions-Tag ohne Vorabversion aus /tags."""
    if not isinstance(daten, list):
        return None
    beste: str | None = None
    for eintrag in daten:
        name = eintrag.get("name") if isinstance(eintrag, dict) else None
        if version_teile(name) is None or ist_vorabversion(name):
            continue
        if beste is None or ist_neuer(name, beste):
            beste = str(name)
    if beste is None:
        return None
    return {
        "tag": beste,
        "version": version_normal(beste),
        "name": beste,
        "url": f"https://github.com/{repo}/releases/tag/{beste}",
        "veroeffentlicht": None,
        "notizen": "",
        "vorab": False,
    }


# ---------------------------------------------------------------- Ergebnis je App


def release_einbauen(
    app: dict[str, Any], release: dict[str, Any] | None, github_fehler: str | None = None
) -> dict[str, Any]:
    """Neueste Version, Update-Status, neues Image, Hinweise und Anleitung in die App übernehmen."""
    neueste = release["version"] if release else None
    update = bool(neueste and app.get("installiert") and ist_neuer(neueste, app["installiert"]))
    neues_image = None
    if release and neueste:
        tag = neues_tag(app.get("tag") if app.get("fest") else None, neueste, release.get("tag"), app.get("repo"))
        neues_image = f"{app['image_name']}:{tag}"
    app.update(
        {
            "neueste": neueste,
            "neuestes_tag": release.get("tag") if release else None,
            "release_name": release.get("name") if release else None,
            "release_url": release.get("url") if release else None,
            "veroeffentlicht": release.get("veroeffentlicht") if release else None,
            "notizen": release.get("notizen") if release else "",
            "update": update,
            "neues_image": neues_image,
            "github_fehler": github_fehler,
        }
    )
    app["hinweise"] = hinweise(app)
    app["zustand_hinweis"] = zustand_hinweis(app)
    app["anleitung"] = anleitung(app)
    app["tipp"] = APP_TIPPS.get((app.get("repo") or "").lower())
    return app


def hinweise(app: dict[str, Any]) -> list[str]:
    """Auffälligkeiten der App, die in der Karte oben im Bereich stehen."""
    liste: list[str] = []
    tag = app.get("tag")
    if app.get("beweglich"):
        if app.get("installiert"):
            vorschlag = (
                f"{app['image_name']}:{neues_tag(None, app['installiert'], app.get('neuestes_tag'), app.get('repo'))}"
            )
            liste.append(
                f"Läuft mit „:{tag or 'latest'}“ – trage eine feste Version ein ({vorschlag}), "
                "sonst kann ein Re-pull ungeplant aktualisieren."
            )
        else:
            liste.append(
                f"Läuft mit „:{tag or 'latest'}“ und das Image verrät seine Version nicht – trage eine "
                "feste Version ein, dann kann ich vergleichen."
            )
    elif not app.get("installiert"):
        liste.append(f"Aus dem Image „{app.get('image')}“ lässt sich keine Version ablesen.")
    elif not app.get("fest"):
        liste.append(
            f"Läuft mit „:{tag}“ – ein Re-pull bringt neue Versionen innerhalb dieser Reihe. Für volle Kontrolle "
            "die genaue Version eintragen."
        )
    if not app.get("repo"):
        liste.append(
            "Kein GitHub-Repo bekannt – trage es in den Optionen der Integration ein (App anpassen), "
            "dann prüfe ich die neueste Version."
        )
    elif app.get("github_fehler"):
        liste.append(f"GitHub: {app['github_fehler']}")
    elif not app.get("neueste"):
        liste.append(f"Auf GitHub ({app['repo']}) habe ich keine Version gefunden.")
    for c in app.get("weitere") or []:
        if c.get("datenbank") and c.get("beweglich"):
            liste.append(
                f"Die Datenbank {c['name']} ({c['image']}) läuft ohne feste Version – trage mindestens die "
                "Hauptversion ein (z. B. postgres:16), sonst kann ein Re-pull sie unbrauchbar machen."
            )
    if (
        image_zerlegen(app.get("image")).get("repository") in PORTAINER_IMAGES
        and app.get("update")
        and "STS" in str(app.get("release_name") or "")
    ):
        liste.append(
            f"{app.get('neueste')} ist eine STS-Version mit kurzem Support (bis zur nächsten Version) – "
            "wer Ruhe will, bleibt bei den LTS-Versionen."
        )
    if zustand_hinweis(app):
        liste.append(zustand_hinweis(app))
    return liste


def zustand_hinweis(app: dict[str, Any]) -> str | None:
    """Hinweis, dass die App nicht läuft (Stand des letzten Abgleichs). Die Karte zeigt stattdessen den aktuellen
    Stand aus „Läuft alles?“ samt Knopf zum Starten, sobald es ihn gibt."""
    if app.get("zustand") == "gestoppt":
        was = f"Der Stack {app['stack']}" if app.get("stack") else f"Der Container {app.get('container')}"
        return f"{was} ist gestoppt."
    if app.get("zustand") and app["zustand"] != "running":
        return f"Der Container {app['container']} läuft gerade nicht ({app['zustand']})."
    return None


def anleitung(app: dict[str, Any]) -> list[str]:
    """Die Update-Schritte – bei einem Update mit der konkreten neuen Image-Zeile."""
    if image_zerlegen(app.get("image")).get("repository") in PORTAINER_IMAGES:
        ziel = f" (neues Image: {app['neues_image']})" if app.get("update") and app.get("neues_image") else ""
        return [
            "Die Release-Notes der neuen Version lesen, vor allem die „Breaking Changes“.",
            "Einen Snapshot vom docker-Ordner machen (Snapshot Replication).",
            f"Im Container Manager unter „Image“ bei Portainer auf „Update verfügbar“ → „Aktualisieren“{ziel} – "
            "oder hier „Update starten“, dann erledigt das Portainers eigener Updater.",
            "Portainer ist dabei etwa eine Minute nicht erreichbar, die Apps laufen weiter.",
        ]
    if app.get("art") == "stack":
        stoppen = "Den Stack in Portainer stoppen und einen Snapshot vom docker-Ordner machen (Snapshot Replication)."
        ort = "Im Stack-Editor"
        abschluss = "dann „Update the stack“"
    else:
        stoppen = "Einen Snapshot vom docker-Ordner machen (Snapshot Replication)."
        ort = "Beim Container in Portainer („Duplicate/Edit“)"
        abschluss = "dann „Deploy the container“"
    if app.get("update") and app.get("neues_image"):
        aendern = (
            f"{ort} die Zeile image: {app['image']} auf {app['neues_image']} ändern, {abschluss}. "
            "Weil sich die Nummer geändert hat, lädt Portainer das neue Image von selbst."
        )
    else:
        aendern = (
            f"{ort} die Versionsnummer im Image ändern, {abschluss}. "
            "Weil sich die Nummer geändert hat, lädt Portainer das neue Image von selbst."
        )
    return [
        "Die Release-Notes der neuen Version lesen, vor allem die „Breaking Changes“.",
        stoppen,
        aendern,
        "Falls etwas nicht läuft: die alte Nummer wieder eintragen und den App-Ordner aus dem Snapshot zurückholen.",
        "Sicherheitsupdates zeitnah einspielen, den Rest kannst du sammeln, z. B. einmal im Monat.",
    ]


def portainer_link(basis_url: str, app: dict[str, Any], stack_ids: dict[tuple[Any, str], int] | None = None) -> str:
    """Adresse des Stacks (oder Containers) in der Portainer-Oberfläche."""
    basis = basis_url.rstrip("/")
    umgebung = app.get("umgebung_id")
    if app.get("art") == "stack" and app.get("stack"):
        stack_id = (stack_ids or {}).get((umgebung, str(app["stack"])))
        if stack_id is not None:
            return (
                f"{basis}/#!/{umgebung}/docker/stacks/{app['stack']}?id={stack_id}&type=2&regular=true"
                "&external=false&orphaned=false"
            )
        return f"{basis}/#!/{umgebung}/docker/stacks"
    return f"{basis}/#!/{umgebung}/docker/containers"


def stack_ids_bilden(stacks: Any) -> dict[tuple[Any, str], int]:
    """/api/stacks → {(Umgebung, Stackname): Stack-ID} für die Links in die Portainer-Oberfläche."""
    ergebnis: dict[tuple[Any, str], int] = {}
    if isinstance(stacks, list):
        for s in stacks:
            if isinstance(s, dict) and s.get("Name") is not None and s.get("Id") is not None:
                ergebnis[(s.get("EndpointId"), str(s["Name"]))] = s["Id"]
    return ergebnis


# ---------------------------------------------------------------- Zwischenversionen und Abhängigkeiten


def _versionen_vergleichen(a: Any, b: Any) -> int:
    return 1 if ist_neuer(a, b) else -1 if ist_neuer(b, a) else 0


def release_liste_unvollstaendig(daten: Any, installiert: Any) -> bool:
    """Reicht die Liste der letzten Releases nicht bis zur installierten Version zurück (sehr alte Version)?"""
    if not isinstance(daten, list) or len(daten) < 50:
        return False
    versionen = [r["version"] for r in (release_auswerten(e) for e in daten) if r]
    return bool(versionen) and all(ist_neuer(v, installiert) for v in versionen)


def zwischen_releases(daten: Any, installiert: Any, neueste: Any) -> list[dict[str, Any]]:
    """Alle stabilen Releases nach der installierten bis zur neuesten Version, neueste zuerst (aus /releases)."""
    if not isinstance(daten, list):
        return []
    liste = []
    gesehen: set[str] = set()
    for eintrag in daten:
        release = release_auswerten(eintrag)
        if not release or release["vorab"] or release["version"] in gesehen:
            continue
        if ist_neuer(release["version"], installiert) and not ist_neuer(release["version"], neueste):
            liste.append(release)
            gesehen.add(release["version"])
    liste.sort(key=cmp_to_key(lambda a, b: _versionen_vergleichen(a["version"], b["version"])), reverse=True)
    return liste


def notizen_zusammenfassen(releases: list[dict[str, Any]]) -> str:
    """Release-Notes mehrerer Versionen untereinander, neueste zuerst."""
    teile = []
    for r in releases:
        kopf = f"## {r.get('name') or r.get('tag')}"
        if r.get("veroeffentlicht"):
            kopf += f"\n_veröffentlicht {str(r['veroeffentlicht'])[:10]}_"
        teile.append(f"{kopf}\n\n{r.get('notizen') or '(keine Notizen)'}")
    return "\n\n---\n\n".join(teile)[:MAX_NOTIZEN]


def release_zu_version(daten: Any, version: Any) -> dict[str, Any] | None:
    """Das Release einer bestimmten Version aus der Liste der letzten Releases (/releases), sonst None."""
    ziel = version_normal(version)
    if ziel is None or not isinstance(daten, list):
        return None
    for eintrag in daten:
        release = release_auswerten(eintrag)
        if release and release["version"] == ziel:
            return release
    return None


def tag_kandidaten(tag: Any, version: Any) -> list[str]:
    """Mögliche GitHub-Tags einer installierten Version: das Image-Tag selbst (wenn es die Version ist), dann ohne
    und mit „v“ – 3.5.1 → ['3.5.1', 'v3.5.1'], Image-Tag v3.31.0 → ['v3.31.0', '3.31.0']."""
    normal = version_normal(version)
    if normal is None:
        return []
    kandidaten: list[str] = []
    for name in (str(tag) if tag and version_normal(tag) == normal else None, normal, f"v{normal}"):
        if name and name not in kandidaten:
            kandidaten.append(name)
    return kandidaten


_BEGLEITER_WORTE = re.compile(
    r"\b(postgres(?:ql)?|postgis|pgvector|mariadb|mysql|mongo(?:db)?|redis|valkey|gotenberg|tika|elasticsearch|"
    r"meilisearch)\b",
    re.IGNORECASE,
)
_PFLICHT_WORTE = re.compile(
    r"\b(require[sd]?|requirement|minimum|at least|upgrade[sd]?|migrat\w*|no longer support\w*|"
    r"drop(?:ped|s)? support|deprecat\w*|breaking|incompatib\w*|must|benötigt|mindestens|nicht mehr unterstützt)",
    re.IGNORECASE,
)
_BREAKING = re.compile(r"\bbreaking\b", re.IGNORECASE)
_RAUSCHEN = re.compile(r"\b(chore|bump(?:ed|s)?|dependabot|deps?)\b|^\W*$", re.IGNORECASE)


def abhaengigkeiten_pruefen(releases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stellen in den Release-Notes, die „Breaking“ melden – als Hinweis vor dem Update.

    Was die Notizen von Datenbank, Redis & Co. verlangen, prüft ``begleiter_pruefen`` gegen die laufenden Container.
    Abhängigkeits-Updates von Bots („Chore(deps): Bump …“) zählen nicht.
    """
    funde: list[dict[str, Any]] = []
    gesehen: set[str] = set()
    for release in releases:
        for zeile in str(release.get("notizen") or "").splitlines():
            text = re.sub(r"^[\s>*\-•#]+", "", zeile).strip()
            if not text or _RAUSCHEN.search(text) or not _BREAKING.search(text):
                continue
            if _BEGLEITER_WORTE.search(text) and anforderungen_lesen(text):
                continue  # steht bei den Begleitern
            kurz = text[:300]
            if kurz.lower() in gesehen:
                continue
            gesehen.add(kurz.lower())
            funde.append({"version": release.get("version"), "text": kurz, "art": "breaking", "sperrt": False})
    return funde[:15]


# ---------------------------------------------------------------- Begleiter: was die Release-Notes verlangen

# Familie, Muster (Release-Notes und Image-Name), Anzeigename, Datenbank (neue Hauptversion = Daten umziehen)
BEGLEITER_FAMILIEN: tuple[tuple[str, str, str, bool], ...] = (
    ("postgres", r"postgres(?:ql)?|postgis|pgvecto[.\-]?rs|pgvector|timescale(?:db)?", "PostgreSQL", True),
    ("mariadb", r"mariadb", "MariaDB", True),
    ("mysql", r"mysql", "MySQL", True),
    ("mongo", r"mongo(?:db)?", "MongoDB", True),
    ("elasticsearch", r"elasticsearch", "Elasticsearch", True),
    ("meilisearch", r"meilisearch", "Meilisearch", True),
    ("redis", r"redis|valkey", "Redis", False),
    ("gotenberg", r"gotenberg", "Gotenberg", False),
    ("tika", r"tika", "Tika", False),
)
_FAMILIE_INFO = {f: (name, db) for f, _, name, db in BEGLEITER_FAMILIEN}

# Versionsnummer direkt nach dem Namen: „PostgreSQL 17“, „Redis >= 7.2“, „PostgreSQL version is now 14“, „(>=14)“
_VERSION_NACH = re.compile(
    r"^[\s(:,]*(?:(?:server|version|versions|release|is|are|now|must|be|should|of|to|from|at|least)\s+){0,4}"
    r"(?:>=|≥|=>|v)?\s*(\d{1,3}(?:\.\d+){0,2})(\+)?",
    re.IGNORECASE,
)
_MINDESTENS = re.compile(
    r"\b(requires?|required|requirements?|minimum|at least|or (?:newer|later|higher|above|greater)|needs?|needed|must|"
    r"benötigt|mindestens|erfordert|upgrade|update to)\b|>=|≥",
    re.IGNORECASE,
)
_NICHT_MEHR = re.compile(
    r"no longer (?:be )?support\w*|drop(?:ped|s|ping)? support|remov\w* support|end of (?:life|support)|"
    r"support\b[^.;]{0,60}?\b(?:dropped|removed)|not supported|unsupported|nicht mehr unterstützt",
    re.IGNORECASE,
)
_VERALTET = re.compile(r"deprecat\w*|veraltet", re.IGNORECASE)
_KEIN_SERVER = re.compile(
    r"\b(client|library|libraries|driver|psycopg\w*|sdk|gem|npm|pip|crate|connector|adapter|orm|prisma|"
    r"sqlalchemy)\b",
    re.IGNORECASE,
)


def begleiter_familie(image: Any) -> str | None:
    """Familie eines Begleiter-Images: 'postgis/postgis:17-3.5-alpine' → 'postgres', 'redis:7.4' → 'redis'."""
    repo = str(image_zerlegen(image).get("repository") or "")
    for familie, muster, _, _ in BEGLEITER_FAMILIEN:
        if re.search(muster, repo):
            return familie
    return None


def begleiter_version(tag: Any, postgis: bool = False) -> tuple[int, ...] | None:
    """Version eines Begleiters aus dem Image-Tag: '16' → (16,), '16.4-alpine' → (16, 4), '17-3.5-alpine' → (17,),
    'pg16-v0.2.0' → (16,); postgis=True: der PostGIS-Teil ('17-3.5-alpine' → (3, 5)). latest, alpine … → None."""
    text = str(tag or "").lower()
    if postgis:
        treffer = re.match(r"^\d+(?:\.\d+)*-(\d+(?:\.\d+)*)", text)
    else:
        treffer = re.match(r"^(?:pg|v)?(\d+(?:\.\d+)*)", text)
    return tuple(int(t) for t in treffer.group(1).split(".")) if treffer else None


def anforderungen_lesen(text: str) -> list[dict[str, Any]]:
    """Was eine Zeile der Release-Notes von Begleitern verlangt.

    'Requires PostgreSQL 17 or newer' → [{familie: postgres, noetig: (17,), art: mindestens, postgis: False}];
    'PostgreSQL 13 is no longer supported' → noetig (14,); nur „deprecated“ → art veraltet (noch kein Muss);
    ohne Versionsnummer noetig None. Client-Bibliotheken und Bot-Updates zählen nicht.
    """
    if _RAUSCHEN.search(text) or _KEIN_SERVER.search(text):
        return []
    nicht_mehr = bool(_NICHT_MEHR.search(text))
    mindestens = bool(_MINDESTENS.search(text)) or bool(re.search(r"\d\+", text))
    if not (nicht_mehr or mindestens or _VERALTET.search(text)):
        return []
    funde: list[dict[str, Any]] = []
    for familie, muster, _, _ in BEGLEITER_FAMILIEN:
        treffer = re.search(rf"\b(?:{muster})\b", text, re.IGNORECASE)
        if not treffer:
            continue
        zahl = _VERSION_NACH.match(text[treffer.end() : treffer.end() + 60])
        noetig = tuple(int(t) for t in zahl.group(1).split(".")) if zahl else None
        # „PostGIS 3.5“ meint die PostGIS-Version, „PostGIS 17“ die PostgreSQL-Version des Images
        postgis = treffer.group(0).lower() == "postgis" and noetig is not None and noetig[0] < 9
        if nicht_mehr:
            art = "mindestens"
            if noetig:
                noetig = (noetig[0] + 1,) if len(noetig) == 1 else (noetig[0], noetig[1] + 1)
        elif mindestens:
            art = "mindestens"
        else:
            art = "veraltet"
        funde.append({"familie": familie, "noetig": noetig, "art": art, "postgis": postgis})
    return funde


def _reicht(laeuft: tuple[int, ...], noetig: tuple[int, ...]) -> bool:
    """Reicht die laufende Version? Ein Tag nur mit Hauptversion ('16') folgt deren neuester Unterversion."""
    if len(laeuft) == 1 and laeuft[0] == noetig[0]:
        return True
    n = max(len(laeuft), len(noetig))
    return laeuft + (0,) * (n - len(laeuft)) >= noetig + (0,) * (n - len(noetig))


def _als_text(version: tuple[int, ...] | None) -> str | None:
    return ".".join(str(t) for t in version) if version else None


def begleiter_pruefen(releases: list[dict[str, Any]], weitere: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Verlangen die Release-Notes (aller Zwischenversionen) etwas von Datenbank, Redis & Co. – und reicht, was läuft?

    Je Begleiter-Container ein Ergebnis:
    - „muss“: die laufende Version ist zu alt. Datenbanken müssen dann zuerst umziehen („datenbank_zuerst“),
      alles andere zieht das Update mit („mitziehen“, neues Image-Tag).
    - „erfuellt“: die laufende Version reicht.
    - „unklar“: keine Versionsnummer in den Notizen oder Version des Containers nicht lesbar (latest) – bitte prüfen.
    - „hinweis“: nur „deprecated“ – noch kein Muss.
    - „nicht_genutzt“: kein solcher Container im Stack – betrifft diese Installation nicht.
    """
    anforderungen: dict[str, list[dict[str, Any]]] = {}
    for release in releases:
        for zeile in str(release.get("notizen") or "").splitlines():
            text = re.sub(r"^[\s>*\-•#]+", "", zeile).strip()
            if not text or not _BEGLEITER_WORTE.search(text):
                continue
            for a in anforderungen_lesen(text):
                a.update(version=release.get("version"), text=text[:300])
                anforderungen.setdefault(a["familie"], []).append(a)

    ergebnisse: list[dict[str, Any]] = []
    for familie, liste in anforderungen.items():
        name, datenbank = _FAMILIE_INFO[familie]
        container = [
            c for c in weitere if not c.get("gleiches_image") and begleiter_familie(c.get("image")) == familie
        ]
        if not container:
            quelle = liste[0]
            ergebnisse.append(
                {
                    "familie": familie,
                    "name": name,
                    "datenbank": datenbank,
                    "container": None,
                    "image": None,
                    "laeuft": None,
                    "noetig": _als_text(quelle["noetig"]),
                    "ergebnis": "nicht_genutzt",
                    "aktion": None,
                    "quelle": {"version": quelle["version"], "text": quelle["text"]},
                    "neues_image": None,
                }
            )
            continue
        for c in container:
            ergebnisse.append(_begleiter_ergebnis(c, liste, name, datenbank, familie))
    return ergebnisse


def _begleiter_ergebnis(
    c: dict[str, Any], liste: list[dict[str, Any]], name: str, datenbank: bool, familie: str
) -> dict[str, Any]:
    tag = image_zerlegen(c.get("image")).get("tag")
    pflicht = [a for a in liste if a["art"] == "mindestens"]
    ergebnis, quelle, laeuft, noetig = "erfuellt", None, None, None
    if not pflicht:
        ergebnis, quelle = "hinweis", liste[0]
    else:
        unklar = None
        erfuellt: list[tuple[tuple[int, ...], dict[str, Any], tuple[int, ...]]] = []
        for a in pflicht:
            version = begleiter_version(tag, postgis=a["postgis"])
            if a["noetig"] is None or version is None:
                unklar = unklar or (a, version)
                continue
            if not _reicht(version, a["noetig"]):
                # die höchste Anforderung zählt
                if quelle is None or a["noetig"] > noetig:
                    ergebnis, quelle, laeuft, noetig = "muss", a, version, a["noetig"]
            else:
                erfuellt.append((a["noetig"], a, version))
        if ergebnis != "muss":
            if unklar is not None:
                ergebnis, quelle, laeuft = "unklar", unklar[0], unklar[1]
                noetig = quelle["noetig"]
            else:
                noetig, quelle, laeuft = max(erfuellt, key=lambda e: e[0])
    return {
        "familie": familie,
        "name": "PostGIS" if quelle and quelle.get("postgis") else name,
        "datenbank": datenbank,
        "container": c.get("name"),
        "image": c.get("image"),
        "laeuft": _als_text(laeuft) or (None if ergebnis == "hinweis" else str(tag or "")) or None,
        "noetig": _als_text(noetig),
        "ergebnis": ergebnis,
        "aktion": ("datenbank_zuerst" if datenbank else "mitziehen") if ergebnis == "muss" else None,
        "quelle": {"version": quelle.get("version"), "text": quelle.get("text")} if quelle else None,
        "neues_image": None,
    }


def begleiter_tag(alt: Any, noetig: tuple[int, ...], tags: list[str] | None) -> str | None:
    """Neues Tag für einen Begleiter, der eine Mindestversion braucht: gleiche Form wie bisher (Zahl der Stellen,
    Zusatz wie -alpine), die neueste passende Version in der verlangten Hauptversion.

    '7.0-alpine', (7, 2) → '7.4-alpine'; '7-alpine', (8,) → '8-alpine'; nichts Passendes → None.
    """
    treffer = re.match(r"^(v?)(\d+(?:\.\d+)*)(.*)$", str(alt or ""))
    if not treffer or not tags:
        return None
    praefix, zahlen, zusatz = treffer.groups()
    stellen = len(zahlen.split("."))
    beste: tuple[tuple[int, ...], str] | None = None
    for tag in tags:
        t = re.match(rf"^{re.escape(praefix)}(\d+(?:\.\d+)*){re.escape(zusatz)}$", str(tag))
        if not t:
            continue
        teile = tuple(int(x) for x in t.group(1).split("."))
        if len(teile) != stellen or teile[0] != noetig[0] or not _reicht(teile, noetig):
            continue
        if beste is None or teile > beste[0]:
            beste = (teile, str(tag))
    return beste[1] if beste else None


def begleiter_planen(pruefung: list[dict[str, Any]], hub_tags: dict[str, list[str] | None]) -> None:
    """Für „mitziehen“: das neue Image aus den Tags auf Docker Hub (fehlt es, bleibt neues_image leer)."""
    for b in pruefung:
        if b.get("aktion") != "mitziehen" or not b.get("image") or not b.get("noetig"):
            continue
        bild = image_zerlegen(b["image"])
        noetig = tuple(int(t) for t in str(b["noetig"]).split("."))
        tag = begleiter_tag(bild.get("tag"), noetig, hub_tags.get(str(bild.get("repository") or "")))
        if tag:
            b["neues_image"] = f"{bild['basis']}:{tag}"


def ist_hauptversionssprung(alt: Any, neu: Any) -> bool:
    """3.5.1 → 4.0.0 ja, 3.5.1 → 3.6.0 nein; bei 0.x zählt schon die zweite Stelle (0.36 → 0.37)."""
    a = version_teile(alt)
    b = version_teile(neu)
    if a is None or b is None:
        return False
    if a[0][0] != b[0][0]:
        return True
    return a[0][0] == 0 and len(a[0]) > 1 and len(b[0]) > 1 and a[0][1] != b[0][1]


def hauptversion_aus_tag(tag: Any) -> int | None:
    """'16' → 16, '17-3.5-alpine' → 17, '7.4-alpine' → 7, 'latest' → None."""
    treffer = re.match(r"^v?(\d{1,3})(?:[.\-]|$)", str(tag or ""))
    return int(treffer.group(1)) if treffer else None


_VORAB_TAG = re.compile(r"alpha|beta|rc\d|[-.]rc|dev|nightly|preview|snapshot|test|edge|unstable", re.IGNORECASE)


def hoechste_hauptversion(tags: Any) -> int | None:
    """Höchste Hauptversion aus einer Liste von Tag-Namen (Docker Hub), ohne Vorabversionen (18beta1, 9.0-rc1 …)."""
    werte = [hauptversion_aus_tag(t) for t in (tags or []) if isinstance(t, str) and not _VORAB_TAG.search(t)]
    werte = [w for w in werte if w is not None]
    return max(werte) if werte else None


def begleiter_bewerten(
    weitere: list[dict[str, Any]], hauptversionen: dict[str, int | None], haupt_image: Any = None
) -> None:
    """Je Begleiter: eingetragene Hauptversion und ob es auf Docker Hub schon eine neuere gibt.

    Begleiter mit demselben Image wie die App (Dawarich: Sidekiq) laufen beim Update der App mit – ohne eigenen Hinweis.
    """
    haupt = image_zerlegen(haupt_image).get("repository") if haupt_image else None
    for c in weitere:
        bild = image_zerlegen(c.get("image"))
        gleich = haupt is not None and bild.get("repository") == haupt
        laeuft = None if gleich else hauptversion_aus_tag(bild.get("tag"))
        neueste = hauptversionen.get(bild.get("repository") or "")
        c["gleiches_image"] = gleich
        c["hauptversion"] = laeuft
        c["neue_hauptversion"] = neueste if laeuft is not None and neueste is not None and neueste > laeuft else None


def gleiches_image(a: Any, b: Any) -> bool:
    """'docker.io/freshrss/freshrss:1.24.3' und 'freshrss/freshrss:1.24.3' sind dasselbe Image."""
    x, y = image_zerlegen(a), image_zerlegen(b)
    if not x.get("repository") or not y.get("repository"):
        return str(a or "") == str(b or "")
    return all(x.get(k) == y.get(k) for k in ("registry", "repository", "tag", "digest"))


# ---------------------------------------------------------------- Installieren


def install_planen(app: dict[str, Any], snapshot_bereit: bool) -> None:
    """Ob und wie sich die App von Home Assistant aus aktualisieren lässt.

    - „update“: neuere Version da → Image-Zeile auf die neue Version ändern.
    - „festschreiben“: läuft mit latest, aber die Version ist bekannt → genau diese Version fest eintragen.
    """
    app.update(
        installierbar=False,
        install_aktion=None,
        install_ziel=None,
        install_image=None,
        install_grund=None,
        install_begleiter=[],
        install_sperre=None,
        snapshot_bereit=snapshot_bereit,
    )
    if image_zerlegen(app.get("image")).get("repository") in PORTAINER_IMAGES:
        # Portainer kann sich nicht über die eigene Schnittstelle neu erstellen – das übernimmt Portainers
        # offizieller Updater als Hilfs-Container (siehe installation.PortainerInstallation)
        if app.get("update") and app.get("neues_image") and app.get("installiert"):
            app.update(
                installierbar=True,
                install_aktion="portainer",
                install_ziel=app["neueste"],
                install_image=app["neues_image"],
            )
        elif app.get("update"):
            app["install_grund"] = "Die laufende Version von Portainer ist unbekannt."
        return
    if app.get("art") != "stack" or app.get("stack_id") is None:
        if app.get("update") or app.get("beweglich"):
            app["install_grund"] = "Nur Stacks, die in Portainer angelegt sind, lassen sich von hier aus aktualisieren."
        return
    if app.get("zustand") == "gestoppt":
        if app.get("update") or app.get("beweglich"):
            app["install_grund"] = "Der Stack ist gestoppt – erst in Portainer starten."
        return
    if not app.get("installiert"):
        if app.get("update") or app.get("beweglich"):
            app["install_grund"] = "Die laufende Version ist unbekannt."
        return
    if app.get("update") and app.get("neues_image"):
        app.update(
            installierbar=True, install_aktion="update", install_ziel=app["neueste"], install_image=app["neues_image"]
        )
        begleiter_einplanen(app)
    elif app.get("beweglich"):
        tag = neues_tag(None, app["installiert"], app.get("neuestes_tag"), app.get("repo"))
        app.update(
            installierbar=True,
            install_aktion="festschreiben",
            install_ziel=app["installiert"],
            install_image=f"{app['image_name']}:{tag}",
        )


def begleiter_einplanen(app: dict[str, Any]) -> None:
    """Begleiter, die laut Release-Notes neuer sein müssen: Redis & Co. zieht das Update mit (neues Image im Stack),
    eine Datenbank muss zuerst umziehen – dann ist das Update gesperrt (bewusst übergehen geht in der Karte)."""
    mit: list[dict[str, Any]] = []
    sperre: list[str] = []
    for b in app.get("begleiter_pruefung") or []:
        if b.get("ergebnis") != "muss":
            continue
        quelle = b.get("quelle") or {}
        wer = f"{app.get('name') or 'Die App'} {quelle.get('version') or app.get('neueste') or ''}".strip()
        if b.get("aktion") == "mitziehen" and b.get("neues_image"):
            mit.append({"container": b.get("container"), "name": b.get("name"), "alt": b["image"], "neu": b["neues_image"]})
        elif b.get("aktion") == "mitziehen":
            sperre.append(
                f"{b.get('name')} ({b.get('container')}) muss mindestens {b.get('noetig')} sein, läuft aber mit "
                f"{b.get('laeuft')} – auf Docker Hub ist kein passendes Image zu finden, bitte von Hand umstellen."
            )
        else:
            sperre.append(
                f"Erst die Datenbank aktualisieren: {wer} braucht {b.get('name')} {b.get('noetig')} oder neuer, "
                f"{b.get('container')} läuft mit {b.get('laeuft')}. Dafür müssen die Daten umziehen – das macht die "
                "Integration noch nicht selbst."
            )
    app["install_begleiter"] = mit
    app["install_sperre"] = " ".join(sperre) or None


def image_ersetzen(datei: str, alt: str, neu: str) -> tuple[str, int]:
    """Image-Zeile(n) im Stack ersetzen: genau dieses Image, bei latest auch ohne Tag geschrieben.

    Benutzen mehrere Dienste dasselbe Image (Dawarich: App und Sidekiq), werden alle umgestellt.
    """
    bild = image_zerlegen(alt)
    basis = bild.get("basis")
    if not basis:
        return datei, 0
    if bild.get("tag") == "latest":
        muster = re.escape(basis) + r"(?::latest)?"
    elif bild.get("tag"):
        muster = re.escape(basis) + ":" + re.escape(str(bild["tag"]))
    else:
        return datei, 0
    regel = re.compile(r"(?<=[\s:\"'=])" + muster + r"(?=[\s\"'#]|$)", re.MULTILINE)
    return regel.subn(neu, datei)


def freigaben_aus_mounts(container: list[dict[str, Any]]) -> list[str]:
    """Freigegebene Ordner der NAS, in denen die Container ihre Daten haben (/volume1/docker/… → docker)."""
    freigaben: set[str] = set()
    for c in container:
        for mount in c.get("Mounts") or []:
            treffer = re.match(r"^/volume\d+/([^/@][^/]*)/", str(mount.get("Source") or "") + "/")
            if mount.get("Type") == "bind" and treffer:
                freigaben.add(treffer.group(1))
    return sorted(freigaben)


def container_name(container: dict[str, Any]) -> str:
    return str((container.get("Names") or ["?"])[0]).lstrip("/")


def container_bereit(container: list[dict[str, Any]], haupt: str | None = None) -> tuple[str, str | None]:
    """("bereit" | "wartet" | "fehler", Text) – alle Container laufen und sind (falls geprüft) gesund.

    Ein Begleiter, der sich sauber beendet hat („Exited (0)“), war eine einmalige Aufgabe (z. B. Migration).
    """
    if not container:
        return "wartet", "noch keine Container"
    for c in container:
        name = container_name(c)
        zustand = str(c.get("State") or "")
        status = str(c.get("Status") or "")
        if zustand == "exited" and status.startswith("Exited (0)") and name != haupt:
            continue
        if zustand in ("exited", "dead"):
            return "fehler", f"Container {name} ist beendet ({status})"
        if zustand != "running":
            return "wartet", f"Container {name}: {status or zustand}"
        if "health: starting" in status or "unhealthy" in status:
            return "wartet", f"Container {name}: {status}"
    return "bereit", None


# ---------------------------------------------------------------- Portainer selbst aktualisieren

PORTAINER_SERVER_LABEL = "io.portainer.server"
UPDATER_REPOSITORY = "portainer/portainer-updater"


def portainer_server(container: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None]:
    """Der laufende Portainer-Container – so, wie ihn Portainers Updater sucht (Kennzeichen io.portainer.server).

    Ohne genau einen solchen Container bricht das Update ab: der Updater würde sonst nach dem Image-Namen suchen
    und könnte dabei den falschen Container erwischen.
    """
    treffer = [
        c
        for c in container
        if c.get("State") == "running"
        and str((c.get("Labels") or {}).get(PORTAINER_SERVER_LABEL, "")).lower() == "true"
    ]
    if not treffer:
        return None, "Kein laufender Portainer-Container mit dem Kennzeichen io.portainer.server gefunden."
    if len(treffer) > 1:
        return None, "Mehrere Portainer-Container gefunden – der Updater wüsste nicht, welchen er nehmen soll."
    image = str(treffer[0].get("Image") or "")
    if image_zerlegen(image).get("repository") not in PORTAINER_IMAGES and not image.startswith("sha256:"):
        return None, f"Der Portainer-Container läuft mit einem unbekannten Image ({image})."
    return treffer[0], None


def docker_socket(server: dict[str, Any]) -> str:
    """Docker-Socket des Hosts – wie ihn der Portainer-Container einbindet (Standard /var/run/docker.sock)."""
    for mount in server.get("Mounts") or []:
        if mount.get("Destination") == "/var/run/docker.sock" and mount.get("Source"):
            return str(mount["Source"])
    return "/var/run/docker.sock"


def updater_tag(tags: Any, ziel: Any) -> str | None:
    """Passende Version des Updaters: genau die Zielversion, sonst die höchste darunter (nie „latest“ – das ist alt)."""
    kandidaten = [
        t for t in (tags or []) if isinstance(t, str) and re.fullmatch(r"\d+\.\d+\.\d+", t) and not ist_neuer(t, ziel)
    ]
    if not kandidaten:
        return None
    return sorted(kandidaten, key=cmp_to_key(_versionen_vergleichen))[-1]


def updater_meldung(logs: Any) -> str | None:
    """Letzte Fehlermeldung aus dem Protokoll des Updaters (JSON-Zeilen), sonst die letzte Zeile."""
    letzte = None
    for zeile in str(logs or "").replace("\r", "").splitlines():
        zeile = zeile.strip()
        if not zeile:
            continue
        try:
            eintrag = json.loads(zeile)
        except ValueError:
            letzte = zeile
            continue
        if not isinstance(eintrag, dict):
            continue
        text = str(eintrag.get("message") or "")
        if eintrag.get("error"):
            text = f"{text} ({eintrag['error']})" if text else str(eintrag["error"])
        if text and (eintrag.get("level") in ("error", "fatal") or letzte is None):
            letzte = text
    return letzte[:300] if letzte else None


# ---------------------------------------------------------------- Läuft alles? (Stacks und Container prüfen, starten)

STACK_INAKTIV = 2  # Status eines in Portainer gestoppten Stacks (aktiv = 1)
HILFS_LABELS = ("pebs.portainer-updates.helfer", "io.portainer.updater")  # kurzlebige Hilfs-Container
GESTOPPT_OK = "gestoppt_ok"  # Option je App: darf gestoppt sein (wie const.APP_GESTOPPT_OK)
LAEUFT = frozenset({"running", "paused"})  # pausiert = bewusst angehalten, zählt nicht als Ausfall
STARTBAR = frozenset({"exited", "created", "dead"})
SELBST_STARTBAR = frozenset({"beendet", "teilweise"})  # in Portainer gestoppte Stacks nur von Hand


def ist_hilfscontainer(c: dict[str, Any]) -> bool:
    """Container, die nicht dauerhaft laufen sollen: Portainers Updater (auch der dieser Integration) und Container
    ohne Stack, die nie liefen (siehe ``nie_gestartet_ohne_stack``)."""
    labels = c.get("labels") or {}
    return nie_gestartet_ohne_stack(c) or any(str(labels.get(k, "")).lower() == "true" for k in HILFS_LABELS)


def exit_code(status: Any) -> int | None:
    """'Exited (137) 2 hours ago' → 137; sonst None."""
    treffer = re.match(r"^\s*Exited \((-?\d+)\)", str(status or ""))
    return int(treffer.group(1)) if treffer else None


def _einmalige_aufgabe(c: dict[str, Any], haupt: dict[str, Any] | None) -> bool:
    """Ein Begleiter, der sich sauber beendet hat (Exited (0)), während die App läuft – z. B. eine Migration.

    Datenbank, Redis & Co. nie: die beenden sich beim Stoppen ebenfalls mit 0, müssen aber laufen.
    """
    return (
        haupt is not None
        and c is not haupt
        and not c.get("helfer")
        and haupt.get("zustand") in LAEUFT
        and c.get("zustand") == "exited"
        and exit_code(c.get("status")) == 0
    )


def container_text(c: dict[str, Any]) -> str:
    """Kurz, was mit einem Container ist, der nicht läuft: „beendet (Code 137)“, „startet ständig neu“ …"""
    zustand = c.get("zustand")
    if zustand == "exited":
        code = exit_code(c.get("status"))
        return f"beendet (Code {code})" if code not in (None, 0) else "beendet"
    return {
        "created": "nie gestartet",
        "dead": "defekt (dead)",
        "restarting": "startet ständig neu",
        "removing": "wird gerade entfernt",
    }.get(str(zustand), f"Zustand {zustand or 'unbekannt'}")


def namen_liste(namen: list[Any]) -> str:
    """['A'] → 'A', ['A', 'B'] → 'A und B', ['A', 'B', 'C'] → 'A, B und C'."""
    liste = [str(n) for n in namen if n]
    if len(liste) <= 1:
        return liste[0] if liste else ""
    return ", ".join(liste[:-1]) + " und " + liste[-1]


def _grund(aus: list[dict[str, Any]]) -> str:
    """„Mealie und Mealie-DB beendet · Redis startet ständig neu“ – gleiche Zustände zusammengefasst."""
    gruppen: dict[str, list[str]] = {}
    for c in aus:
        gruppen.setdefault(container_text(c), []).append(c["name"])
    return " · ".join(f"{namen_liste(namen)} {text}" for text, namen in gruppen.items())


def einheit_bewerten(
    mitglieder: list[dict[str, Any]], haupt: dict[str, Any] | None, stack_inaktiv: bool = False
) -> dict[str, Any]:
    """Läuft die App? → zustand, grund, aus (Container, die nicht laufen), zu_starten, startbar.

    zustand: „laeuft“, „beendet“ (die App selbst läuft nicht), „teilweise“ (die App läuft, ein Begleiter nicht),
    „gestoppt“ (in Portainer gestoppt) oder „startet_neu“ (Docker startet einen Container ständig neu – Starten hilft
    da nicht). Ein Begleiter, der sich sauber beendet hat, während die App läuft, war eine einmalige Aufgabe.
    Startreihenfolge: Datenbank & Co. zuerst, die App zuletzt – wie es Compose mit depends_on täte.
    """
    aus = [c for c in mitglieder if c.get("zustand") not in LAEUFT and not _einmalige_aufgabe(c, haupt)]
    startbar = sorted(
        (c for c in aus if c.get("zustand") in STARTBAR and c.get("cid")),
        key=lambda c: (c is haupt, not c.get("helfer"), c["name"]),
    )
    ergebnis: dict[str, Any] = {
        "aus": [{"name": c["name"], "text": container_text(c), "status": c.get("status")} for c in aus],
        "zu_starten": [{"id": c["cid"], "name": c["name"]} for c in startbar],
    }
    if stack_inaktiv and not any(c.get("zustand") in LAEUFT for c in mitglieder):
        return {**ergebnis, "zustand": "gestoppt", "grund": "in Portainer gestoppt", "startbar": True}
    if not aus:
        return {**ergebnis, "zustand": "laeuft", "grund": "", "startbar": False}
    if not startbar:
        neu = any(c.get("zustand") == "restarting" for c in aus)
        return {**ergebnis, "zustand": "startet_neu" if neu else "beendet", "grund": _grund(aus), "startbar": False}
    haupt_laeuft = haupt is not None and haupt.get("zustand") in LAEUFT
    return {**ergebnis, "zustand": "teilweise" if haupt_laeuft else "beendet", "grund": _grund(aus), "startbar": True}


NEUSTART_OK = frozenset({"always", "unless-stopped"})  # startet Docker nach einem Neustart der NAS von selbst


def ohne_neustart(
    mitglieder: list[dict[str, Any]], haupt: dict[str, Any] | None, regeln: dict[str, str] | None
) -> list[dict[str, str]]:
    """Container, die Docker nach einem Neustart der NAS nicht von selbst startet: Neustart-Regel „no“ oder
    „on-failure“ (die greift nur nach einem Absturz – beim Herunterfahren beenden sich die Container aber sauber).

    Einmalige Aufgaben (sauber beendet, während die App läuft) sollen gar nicht neu starten – die zählen nicht.
    Container, deren Regel noch nicht bekannt ist, ebenso wenig.
    """
    ergebnis = []
    for c in mitglieder:
        regel = (regeln or {}).get(c.get("cid") or "")
        if regel is None or regel in NEUSTART_OK or _einmalige_aufgabe(c, haupt):
            continue
        ergebnis.append({"name": c["name"], "regel": regel, "cid": c.get("cid")})
    return ergebnis


def regel_offen(mitglieder: list[dict[str, Any]], regeln: dict[str, str] | None) -> int:
    """Wie viele Container, deren Neustart-Regel noch nicht nachgeschlagen ist (gerade neu angelegt)."""
    return sum(1 for c in mitglieder if (regeln or {}).get(c.get("cid") or "") is None)


def einheiten_bilden(
    container: list[dict[str, Any]],
    stacks: Any = None,
    optionen: dict[str, dict[str, Any]] | None = None,
    namen: dict[str, str] | None = None,
    regeln: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Container aus Portainer (wie bei apps_bilden) → je App eine Einheit: läuft sie, und was wäre zu starten?

    Dazu kommen in Portainer gestoppte Stacks – deren Container entfernt Portainer beim Stoppen. Hilfs-Container
    (Updater, nie gestartete ohne Stack) zählen nicht, ausgeblendete Apps auch nicht. Apps mit „Darf gestoppt sein“
    stehen mit ``ueberwacht: False`` drin. ``namen``: Anzeigenamen je App-ID (aus dem letzten Abgleich) für gestoppte
    Stacks, von denen kein Container mehr da ist. ``regeln``: Neustart-Regel je Container-ID (docker inspect) – daraus
    ``ohne_neustart``.
    """
    optionen = optionen or {}
    stack_ids = stack_ids_bilden(stacks)
    inaktiv = {
        slug(f"{s.get('EndpointId')}_{s['Name']}"): s
        for s in (stacks if isinstance(stacks, list) else [])
        if isinstance(s, dict) and s.get("Status") == STACK_INAKTIV and s.get("Name") is not None
    }
    einheiten: dict[str, dict[str, Any]] = {}
    for app_id, mitglieder in _gruppen(container, ist_hilfscontainer).items():
        opt = optionen.get(app_id) or {}
        if opt.get("aus"):
            continue
        projekt = mitglieder[0]["projekt"]
        haupt = _haupt(mitglieder, opt)
        umgebung = haupt["umgebung_id"]
        einheiten[app_id] = {
            "id": app_id,
            "name": _app_name(haupt, opt, projekt, repo_normal(opt.get("repo")) or haupt["repo"]),
            "art": "stack" if projekt else "container",
            "stack": projekt,
            "stack_id": stack_ids.get((umgebung, str(projekt))) if projekt else None,
            "umgebung_id": umgebung,
            "umgebung": haupt["umgebung"],
            "haupt": haupt["name"],
            "container": [{"name": c["name"], "zustand": c.get("zustand")} for c in mitglieder],
            "ueberwacht": not opt.get(GESTOPPT_OK),
            "ohne_neustart": ohne_neustart(mitglieder, haupt, regeln),
            "regel_offen": regel_offen(mitglieder, regeln),
            **einheit_bewerten(mitglieder, haupt, app_id in inaktiv),
        }
    for app_id, s in inaktiv.items():
        opt = optionen.get(app_id) or {}
        if app_id in einheiten or opt.get("aus"):
            continue
        name = str(opt.get("name") or "").strip() or (namen or {}).get(app_id) or anzeigename(None, str(s["Name"]))
        einheiten[app_id] = {
            "id": app_id,
            "name": name,
            "art": "stack",
            "stack": str(s["Name"]),
            "stack_id": s.get("Id"),
            "umgebung_id": s.get("EndpointId"),
            "umgebung": None,
            "haupt": None,
            "container": [],
            "ueberwacht": not opt.get(GESTOPPT_OK),
            "ohne_neustart": [],
            "regel_offen": 0,
            **einheit_bewerten([], None, True),
        }
    return einheiten


def portainer_container_name(container: list[dict[str, Any]]) -> str | None:
    """Name des Portainer-Containers (Kennzeichen io.portainer.server) – zum Starten über die DSM, falls Portainer
    einmal nicht antwortet. ``container`` wie bei apps_bilden."""
    for eintrag in container:
        daten = eintrag.get("daten") or {}
        if str((daten.get("Labels") or {}).get(PORTAINER_SERVER_LABEL, "")).lower() == "true":
            return container_name(daten)
    return None


def dsm_portainer(liste: Any, name: str | None = None) -> dict[str, Any] | None:
    """Den Portainer-Container in der Liste des Container Managers (DSM) finden: über den Namen, sonst das Image."""
    eintraege = [c for c in (liste if isinstance(liste, list) else []) if isinstance(c, dict)]
    if name:
        for c in eintraege:
            if str(c.get("name") or "").lstrip("/") == name:
                return c
    for c in eintraege:
        konfig = c.get("Config") if isinstance(c.get("Config"), dict) else {}
        if image_zerlegen(c.get("image") or konfig.get("Image")).get("repository") in PORTAINER_IMAGES:
            return c
    return None


def dsm_laeuft(c: dict[str, Any]) -> bool | None:
    """Läuft ein Container laut Container Manager? None, wenn die Antwort es nicht verrät."""
    zustand = c.get("State") if isinstance(c.get("State"), dict) else {}
    status = c.get("status") if isinstance(c.get("status"), str) else zustand.get("Status")
    if isinstance(status, str) and status:
        return status.lower() == "running"
    laeuft = zustand.get("Running")
    return bool(laeuft) if laeuft is not None else None


def start_meldung(apps: list[dict[str, Any]]) -> tuple[str, str]:
    """(status, meldung) nach einem Start: „erfolgreich“, „teilweise“ oder „fehlgeschlagen“ – mit Grund je App."""
    gut = [a.get("name") for a in apps if a.get("ok")]
    schlecht = [a for a in apps if not a.get("ok")]
    if not apps:
        return "erfolgreich", "Es war nichts zu starten."
    teile = [f"{namen_liste(gut)} {'läuft' if len(gut) == 1 else 'laufen'} wieder."] if gut else []
    for a in schlecht:
        teile.append(f"{a.get('name')}: {str(a.get('text') or 'ließ sich nicht starten').rstrip('.')}.")
    status = "erfolgreich" if not schlecht else "teilweise" if gut else "fehlgeschlagen"
    return status, " ".join(teile)


# ---------------------------------------------------------------- Neustart-Regel umstellen

NEUSTART_ZIEL = "unless-stopped"
_SERVICES = re.compile(r"^services:\s*(?:#.*)?$")
_DIENST_KOPF = re.compile(r"""^(?P<einzug> +)(?P<name>[A-Za-z0-9._-]+|"[^"\n]+"|'[^'\n]+'):\s*(?:#.*)?$""")
_RESTART_ZEILE = re.compile(
    r"""^(?P<einzug> +)restart:[ \t]*(?P<wert>"[^"\n]*"|'[^'\n]*'|[^\s#]*)[ \t]*(?P<kommentar>#.*)?\s*$"""
)
_SCHLUESSEL = re.compile(r"^ +(?P<name>[A-Za-z_]+):(?:\s|$)")
_WERT = re.compile(r"""^ +[A-Za-z_]+:[ \t]*(?P<wert>"[^"\n]*"|'[^'\n]*'|[^\s#]*)""")
# deploy.restart_policy.condition → Docker: „any“ heißt „always“
_DEPLOY_OK = frozenset({"any", "always", "unless-stopped"})


def regel_umstellbar(e: dict[str, Any]) -> str | None:
    """Lässt sich die Neustart-Regel dieser App von hier umstellen? None = ja, sonst der Grund.

    Stacks aus Portainer: in der Stack-Datei (die App startet dabei kurz neu). Einzelne Container: direkt am Container,
    ohne Neustart. Stacks, die nicht Portainer verwaltet (z. B. Projekte aus dem Container Manager), nicht – bei denen
    käme die alte Regel mit dem nächsten Bereitstellen zurück.
    """
    if e.get("art") == "stack" and e.get("stack_id") is None:
        return (
            "den Stack verwaltet nicht Portainer – bitte dort umstellen, wo er angelegt wurde (z. B. im Container "
            "Manager unter Projekt)"
        )
    return None


def _einzug(zeile: str) -> int:
    return len(zeile) - len(zeile.lstrip(" "))


def _hat_inhalt(zeile: str) -> bool:
    text = zeile.strip()
    return bool(text) and not text.startswith("#")


def _block(zeilen: list[str], kopf: int, bis: int) -> list[int]:
    """Zeilen mit Inhalt, die zum Schlüssel in Zeile ``kopf`` gehören (tiefer eingerückt, bis vor ``bis``)."""
    tiefe = _einzug(zeilen[kopf])
    ergebnis = []
    for i in range(kopf + 1, bis):
        if not _hat_inhalt(zeilen[i]):
            continue
        if _einzug(zeilen[i]) <= tiefe:
            break
        ergebnis.append(i)
    return ergebnis


def _deploy_regel(zeilen: list[str], eigene: list[int], einzug: int, bis: int) -> str | None:
    """Wert von ``deploy: restart_policy: condition`` eines Dienstes – "" ohne condition, None ohne restart_policy."""
    for i in eigene:
        m = _SCHLUESSEL.match(zeilen[i])
        if not m or m.group("name") != "deploy" or _einzug(zeilen[i]) != einzug:
            continue
        for j in _block(zeilen, i, bis):
            m2 = _SCHLUESSEL.match(zeilen[j])
            if not m2 or m2.group("name") != "restart_policy":
                continue
            for k in _block(zeilen, j, bis):
                m3 = _SCHLUESSEL.match(zeilen[k])
                if m3 and m3.group("name") == "condition":
                    w = _WERT.match(zeilen[k])
                    return (w.group("wert") if w else "").strip("\"'")
            return ""
    return None


def neustart_regel_setzen(
    datei: str, ziel: str = NEUSTART_ZIEL, vorher: dict[str, str] | None = None
) -> tuple[str, list[str]]:
    """Stack-Datei: bei jedem Dienst die Neustart-Regel auf „unless-stopped“ → (neue Datei, umgestellte Dienste).

    Eine vorhandene restart-Zeile wird ersetzt, eine fehlende direkt unter dem Namen des Dienstes ergänzt. Dienste mit
    „always“ oder „unless-stopped“ bleiben, wie sie sind. Die Datei wird zeilenweise bearbeitet, damit Kommentare,
    Reihenfolge und Schreibweise bleiben. Erkennt die Funktion den Aufbau nicht (Tabs, Dienste in Kurzschreibweise,
    Regel unter ``deploy: restart_policy`` – die ginge in Docker Compose vor …), kommt ValueError mit dem Grund; dann
    bleibt die Datei unangetastet. Mit PyYAML (in Home Assistant immer da) wird das Ergebnis gegengeprüft: außer der
    Neustart-Regel darf sich nichts geändert haben. ``vorher`` bekommt je Dienst die bisherige Regel ("" = keine).
    """
    vorher = vorher if vorher is not None else {}
    crlf = "\r\n" in datei
    zeilen = (datei.replace("\r\n", "\n") if crlf else datei).split("\n")
    if any(re.match(r"^ *\t", z) for z in zeilen):
        raise ValueError("die Stack-Datei rückt mit Tabs ein – bitte von Hand umstellen")
    start = next((i for i, z in enumerate(zeilen) if _SERVICES.match(z)), None)
    if start is None:
        raise ValueError("in der Stack-Datei steht kein Abschnitt „services:“")
    ende = next(
        (i for i in range(start + 1, len(zeilen)) if _hat_inhalt(zeilen[i]) and not zeilen[i].startswith(" ")),
        len(zeilen),
    )
    inhalt = [i for i in range(start + 1, ende) if _hat_inhalt(zeilen[i])]
    if not inhalt:
        raise ValueError("unter „services:“ steht kein Dienst")
    dienst_einzug = _einzug(zeilen[inhalt[0]])
    if any(_einzug(zeilen[i]) < dienst_einzug for i in inhalt):
        raise ValueError("die Einrückung unter „services:“ ist uneinheitlich")
    koepfe = [i for i in inhalt if _einzug(zeilen[i]) == dienst_einzug]
    for i in koepfe:
        if not _DIENST_KOPF.match(zeilen[i]):
            raise ValueError(f"den Dienst in Zeile {i + 1} kann ich nicht lesen („{zeilen[i].strip()[:60]}“)")

    ersetzen: dict[int, str] = {}
    einfuegen: list[tuple[int, str]] = []
    umgestellt: list[str] = []
    for n, kopf in enumerate(koepfe):
        bis = koepfe[n + 1] if n + 1 < len(koepfe) else ende
        name = _DIENST_KOPF.match(zeilen[kopf]).group("name").strip("\"'")  # type: ignore[union-attr]
        eigene = [i for i in inhalt if kopf < i < bis]
        if not eigene:
            raise ValueError(f"beim Dienst {name} steht nichts darunter")
        einzug = _einzug(zeilen[eigene[0]])
        deploy = _deploy_regel(zeilen, eigene, einzug, bis)
        if deploy is not None:
            vorher[name] = f"deploy: {deploy or '–'}"
            if deploy in _DEPLOY_OK:
                continue
            raise ValueError(
                f"beim Dienst {name} steht die Neustart-Regel unter „deploy: restart_policy“ – die geht vor und lässt "
                "sich von hier nicht sicher umstellen, bitte in Portainer von Hand ändern"
            )
        treffer = None
        for i in eigene:
            if _einzug(zeilen[i]) != einzug or not zeilen[i].lstrip(" ").startswith("restart:"):
                continue
            m = _RESTART_ZEILE.match(zeilen[i])
            if m is None or m.group("wert") in ("", "|", "|-", ">", ">-"):  # Wert fehlt oder steht darunter
                raise ValueError(f"die Zeile „{zeilen[i].strip()[:60]}“ beim Dienst {name} kann ich nicht lesen")
            treffer = (i, m)
            break
        if treffer is not None:
            i, m = treffer
            vorher[name] = m.group("wert").strip("\"'")
            if vorher[name] in NEUSTART_OK:
                continue
            kommentar = f"  {m.group('kommentar')}" if m.group("kommentar") else ""
            ersetzen[i] = f"{m.group('einzug')}restart: {ziel}{kommentar}"
        else:
            vorher[name] = ""
            einfuegen.append((kopf + 1, f"{' ' * einzug}restart: {ziel}"))
        umgestellt.append(name)
    for i, zeile in ersetzen.items():
        zeilen[i] = zeile
    for i, zeile in sorted(einfuegen, reverse=True):
        zeilen.insert(i, zeile)
    neu = "\n".join(zeilen)
    if crlf:
        neu = neu.replace("\n", "\r\n")
    if umgestellt:
        _gegenpruefen(datei, neu, umgestellt, ziel)
    return neu, umgestellt


def _gegenpruefen(alt: str, neu: str, umgestellt: list[str], ziel: str) -> None:
    """Mit PyYAML lesen: außer der Neustart-Regel der umgestellten Dienste darf sich nichts geändert haben."""
    try:
        import yaml
    except ImportError:  # außerhalb von Home Assistant
        return
    try:
        vorher = yaml.safe_load(alt)
    except yaml.YAMLError:
        return  # z. B. eigene Tags – dann muss die zeilenweise Prüfung reichen
    try:
        nachher = yaml.safe_load(neu)
    except yaml.YAMLError as err:
        raise ValueError("nach dem Umstellen wäre die Stack-Datei kein gültiges YAML mehr – abgebrochen") from err
    if not isinstance(vorher, dict) or not isinstance(nachher, dict) or not isinstance(vorher.get("services"), dict):
        raise ValueError("die Stack-Datei hat einen unerwarteten Aufbau – abgebrochen")
    dienste = dict(vorher["services"])
    for name in umgestellt:
        if not isinstance(dienste.get(name), dict):
            raise ValueError(f"den Dienst {name} finde ich nach dem Umstellen nicht wieder – abgebrochen")
        dienste[name] = {**dienste[name], "restart": ziel}
    if nachher != {**vorher, "services": dienste}:
        raise ValueError("nach dem Umstellen hätte sich mehr als die Neustart-Regel geändert – abgebrochen")


def datei_merkmale(datei: str) -> list[str]:
    """Was in einer Stack-Datei die Neustart-Regel woanders festlegen könnte – nur Stichworte, kein Inhalt."""
    merkmale = []
    for wort, muster in (
        ("deploy", r"^\s+deploy:"),
        ("restart_policy", r"restart_policy"),
        ("extends", r"^\s+extends:"),
        ("Anker (<<:)", r"<<:"),
        ("Variablen (${…})", r"restart:\s*\$\{"),
    ):
        if re.search(muster, datei, re.MULTILINE):
            merkmale.append(wort)
    return merkmale


def regel_bericht(info: dict[str, Any] | None) -> str:
    """Kurz, was beim Umstellen eines Stacks passiert ist – für das Ergebnis und das Protokoll."""
    if not info:
        return ""
    teile = []
    vorher = info.get("vorher") or {}
    if info.get("dienste"):
        aenderungen = [f"{n}: {vorher.get(n) or 'keine'} → {NEUSTART_ZIEL}" for n in info["dienste"]]
        teile.append(f"Stack-Datei geändert ({', '.join(aenderungen)})")
    elif "dienste" in info:
        teile.append("Stack-Datei stimmte schon")
    if info.get("ids_vorher") is not None and info.get("ids_nachher") is not None:
        neu = len(set(info["ids_nachher"]) - set(info["ids_vorher"]))
        teile.append(f"Container neu angelegt: {neu} von {len(info['ids_nachher'])}")
    return " · ".join(teile)


def regel_meldung(apps: list[dict[str, Any]]) -> tuple[str, str]:
    """(status, meldung) nach dem Umstellen der Neustart-Regel – wie start_meldung."""
    gut = [a.get("name") for a in apps if a.get("ok")]
    schlecht = [a for a in apps if not a.get("ok")]
    if not apps:
        return "erfolgreich", "Es war nichts umzustellen."
    teile = []
    if gut:
        teile.append(
            f"{namen_liste(gut)} {'startet' if len(gut) == 1 else 'starten'} jetzt auch nach einem Neustart der NAS "
            "von selbst."
        )
    for a in apps:
        if a.get("ok") and a.get("hinweis"):
            teile.append(f"Hinweis zu {a.get('name')}: {str(a['hinweis']).rstrip('.')}.")
    for a in schlecht:
        teile.append(f"{a.get('name')}: {str(a.get('text') or 'ließ sich nicht umstellen').rstrip('.')}.")
    status = "erfolgreich" if not schlecht else "teilweise" if gut else "fehlgeschlagen"
    return status, " ".join(teile)


# ------------------------------------------------------------ peBs-Verbund (ab 1.16.0)
# Zentrale im peBs Assistenten (ab 1.69.0, Beschreibung dort in docs/verbund.md). Unter „Vor dem Update prüfen“ entstehen
# über „Weitergeben“ Aufgaben („Update am Wochenende“) und Claude-Fragen. Ist genau diese Version installiert, meldet die
# Integration das der Zentrale mit dem Schlüssel aus „Weitergeben“ – sie hakt die Aufgabe in peBs Familienaufgaben ab
# und legt Claude-Fragen ab.

VERBUND_QUELLE = "peBs Portainer-Updates"  # = HERKUNFT in der Karte (Quelle in „Weitergeben“)


def wg_schluessel(quelle: str, eintrag_id: str) -> str:
    """Schlüssel eines Eintrags wie PebsWeitergeben.schluessel in der Karte (FNV-1a über UTF-16, Basis 36)."""
    h = 0x811C9DC5
    roh = f"{quelle}|{eintrag_id}".encode("utf-16-le")
    for i in range(0, len(roh), 2):
        h ^= roh[i] | (roh[i + 1] << 8)
        h = (h * 0x01000193) & 0xFFFFFFFF
    ziffern = "0123456789abcdefghijklmnopqrstuvwxyz"
    aus = ""
    while True:
        h, r = divmod(h, 36)
        aus = ziffern[r] + aus
        if not h:
            return f"w{aus}"


def verbund_meldung(entity_id: str, version: str, titel: str) -> dict[str, str]:
    """Meldung „Update installiert“ (ohne herkunft) – id wie in „Weitergeben“ der Karte:
    `pruefen:<Entität des Updates>:<neue Version>`."""
    eid = f"pruefen:{entity_id}:{version}"
    return {"id": eid, "status": "erledigt", "titel": f"{titel or entity_id}: Update auf {version}"[:200],
            "schluessel": wg_schluessel(VERBUND_QUELLE, eid)}


def installiert_jetzt(wartet: str | None, installiert: str | None) -> bool:
    """Die Version, auf die ein Update wartete, ist jetzt installiert."""
    return bool(wartet) and wartet == installiert
