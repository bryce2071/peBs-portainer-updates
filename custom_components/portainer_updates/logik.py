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


def apps_bilden(
    container: list[dict[str, Any]], optionen: dict[str, dict[str, Any]] | None = None
) -> dict[str, dict[str, Any]]:
    """Container aus Portainer → Apps (je Compose-Stack eine, sonst je Container eine).

    ``container``: [{"umgebung": {"id", "name"}, "daten": <Eintrag aus /docker/containers/json>}, …]
    ``optionen``: je App-ID {"repo", "haupt", "name", "aus", "hinweis"} aus den Optionen der Integration.
    """
    optionen = optionen or {}
    gruppen: dict[str, list[dict[str, Any]]] = {}
    for eintrag in container:
        c = _container_eintrag(eintrag.get("umgebung") or {}, eintrag.get("daten") or {})
        schluessel = c["projekt"] or c["name"]
        app_id = slug(f"{c['umgebung_id']}_{schluessel}")
        gruppen.setdefault(app_id, []).append(c)

    apps: dict[str, dict[str, Any]] = {}
    for app_id, mitglieder in gruppen.items():
        mitglieder.sort(key=lambda c: c["name"])
        opt = optionen.get(app_id) or {}
        projekt = mitglieder[0]["projekt"]
        kandidaten = [c for c in mitglieder if not c["helfer"]] or mitglieder
        haupt = next((c for c in mitglieder if c["name"] == opt.get("haupt")), None) or _bevorzugt(kandidaten, projekt)
        repo, repo_quelle = haupt["repo"], haupt["repo_quelle"]
        eigenes_repo = repo_normal(opt.get("repo"))
        if eigenes_repo:
            repo, repo_quelle = eigenes_repo, "option"
        rohname = projekt or haupt["name"]
        bild = haupt["bild"]
        apps[app_id] = {
            "id": app_id,
            "art": "stack" if projekt else "container",
            "stack": projekt,
            "umgebung_id": haupt["umgebung_id"],
            "umgebung": haupt["umgebung"],
            "name": str(opt.get("name") or "").strip() or anzeigename(repo, rohname),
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
    if app.get("zustand") == "gestoppt":
        was = f"Der Stack {app['stack']}" if app.get("stack") else f"Der Container {app.get('container')}"
        liste.append(f"{was} ist gestoppt.")
    elif app.get("zustand") and app["zustand"] != "running":
        liste.append(f"Der Container {app['container']} läuft gerade nicht ({app['zustand']}).")
    return liste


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
    """Stellen in den Release-Notes, die Datenbank, Redis & Co. betreffen oder „Breaking“ melden.

    Erwähnt eine Zeile einen Begleiter zusammen mit einer Anforderung („requires PostgreSQL 15“, „minimum Redis
    version“), sperrt sie das Installieren, bis du es bestätigst. „Breaking Changes“ allein ist nur ein Hinweis.
    Abhängigkeits-Updates von Bots („Chore(deps): Bump …“) zählen nicht.
    """
    funde: list[dict[str, Any]] = []
    gesehen: set[str] = set()
    for release in releases:
        for zeile in str(release.get("notizen") or "").splitlines():
            text = re.sub(r"^[\s>*\-•#]+", "", zeile).strip()
            if not text or _RAUSCHEN.search(text):
                continue
            begleiter = _BEGLEITER_WORTE.search(text)
            if begleiter and _PFLICHT_WORTE.search(text):
                art, sperrt = "begleiter", True
            elif _BREAKING.search(text):
                art, sperrt = "breaking", False
            else:
                continue
            kurz = text[:300]
            if kurz.lower() in gesehen:
                continue
            gesehen.add(kurz.lower())
            funde.append({"version": release.get("version"), "text": kurz, "art": art, "sperrt": sperrt})
    return funde[:15]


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
    elif app.get("beweglich"):
        tag = neues_tag(None, app["installiert"], app.get("neuestes_tag"), app.get("repo"))
        app.update(
            installierbar=True,
            install_aktion="festschreiben",
            install_ziel=app["installiert"],
            install_image=f"{app['image_name']}:{tag}",
        )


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
