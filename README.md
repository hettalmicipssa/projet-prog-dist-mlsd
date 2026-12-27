# MLBench — Plateforme microservices de gestion de datasets et d'evaluation de modeles ML

Projet realise dans le cadre du Master MLSD (Architecture distribuee, Docker, Kubernetes, Service Mesh et Cloud).

## Presentation

MLBench permet d'importer des jeux de donnees CSV (ou de charger des jeux de donnees exemples), de lancer des evaluations de modeles `scikit-learn` (classification et regression) via gRPC, d'archiver les rapports d'evaluation sur un volume persistant Kubernetes et de suivre les evenements et alertes de sous-performance via une file Redis.

## Architecture

```
                        Navigateur / Client
                                 |
                           HTTPS (port 443)
                                 v
                     [ Istio Ingress Gateway ]
                      /          |          \
                     /         /api/*       /events/*
                    v            v            v
              [ web-ui ]   [ dataset-api ]  [ alert-service ]
             (Nginx :8080) (FastAPI :8000)  (FastAPI + BRPOP :8001)
                              /   |    \             ^
                        gRPC / SQL|     \ LPUSH      | BRPOP
                     (:50051)     |      \           |
                            v     v       v          |
                [ eval-service ] [ postgres ]   [ redis ]
                 (gRPC + sklearn) (StatefulSet   (Deployment
                                    + PVC 2Gi)    Redis 7.4)
                       dataset-api --> [ PVC mlbench-data-pvc (1Gi) ]
                                       (/data/datasets et /data/reports)
```

### Services

- **`services/dataset-api` (Python / FastAPI, REST :8000)** : CRUD des datasets, validation CSV, stockage des fichiers et rapports JSON sur le volume `/data`, persistance des metadonnees et des runs dans PostgreSQL (ou SQLite en memoire pour les tests unitaires), appel client gRPC vers `eval-service`, publication d'evenements dans Redis (`LPUSH mlbench:events`).
- **`services/eval-service` (Python / gRPC :50051 + health HTTP :8081)** : contrat defini dans `proto/evaluation.proto`. Execute des pipelines `scikit-learn` (`logistic_regression`, `random_forest`, `svm`, `knn`, `linear_regression`, `ridge`, `random_forest_regressor`) et renvoie les metriques et la matrice de confusion.
- **`services/alert-service` (Python / FastAPI :8001 + worker Redis)** : consomme en continu la liste `mlbench:events` via `BRPOP`, journalise les evenements dans PostgreSQL (`audit_events`) et declenche automatiquement une alerte `LOW_PERFORMANCE_ALERT` si le score principal est inferieur au seuil configure (`SCORE_THRESHOLD=0.78`).
- **`services/web-ui` (Nginx unprivileged :8080)** : interface web HTML/CSS/JS pour gerer les datasets, previsualiser les CSV, lancer et comparer des evaluations gRPC, telecharger les rapports JSON et consulter les alertes Redis.

### Evenements Redis

File principale : `mlbench:events` (archive des messages traites : `mlbench:events:processed`).

| Evenement | Emetteur | Description |
| :--- | :--- | :--- |
| `DATASET_UPLOADED` | `dataset-api` | Enregistrement d'un nouveau dataset CSV |
| `DATASET_DELETED` | `dataset-api` | Suppression d'un dataset et de ses rapports |
| `EVALUATION_STARTED` | `dataset-api` | Demarrage d'une evaluation gRPC |
| `EVALUATION_COMPLETED` | `dataset-api` | Fin d'une evaluation avec score principal et duree |
| `LOW_PERFORMANCE_ALERT` | `alert-service` | Genere automatiquement si `primary_score < SCORE_THRESHOLD` |

## Securite mise en place

- **RBAC Kubernetes** (`k8s/base/security/rbac.yaml`) : un `ServiceAccount` dedie par microservice avec `automountServiceAccountToken: false`, plus un compte `mlbench-observer-sa` limite en lecture seule via `Role`/`RoleBinding` (sans acces aux `Secret`).
- **Istio Service Mesh** (`k8s/base/security/istio-security.yaml`) :
  - `PeerAuthentication` en mode `STRICT` sur le namespace `mlbench` (mTLS obligatoire entre tous les pods).
  - `AuthorizationPolicy` en mode `deny-all` par defaut, avec regles explicites L7/L4 par principal SPIFFE (par exemple, seul `dataset-api-sa` peut appeler `eval-service` en gRPC).
- **NetworkPolicies** (`k8s/base/security/network-policies.yaml`) : `default-deny-ingress` et ouverture stricte des ports necessaires (`5432` Postgres, `6379` Redis, `50051` gRPC, `8000`/`8001`/`8080` depuis `istio-system`).
- **HTTPS / TLS** (`k8s/base/istio-gateway.yaml`, `scripts/generate-tls.sh`) : redirection HTTP 80 vers HTTPS 443 sur l'Istio Ingress Gateway avec TLS 1.2+.
- **Conteneurs durcis** : builds multi-stages, images `slim`/`alpine`, execution non-root (`runAsNonRoot: true`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `seccompProfile: RuntimeDefault`).
- **Audit et CI/CD** (`.github/workflows/ci-cd.yml`, `scripts/security-audit.sh`) : tests `pytest`, scan Trivy (manifests Kubernetes + CVEs sur les 4 images Docker), scan Kubescape (framework NSA), publication sur Docker Hub avec Personal Access Token et tags versionnes.

## Structure du depot

```
.
├── .github/workflows/ci-cd.yml
├── docker-compose.yml
├── proto/evaluation.proto
├── services/
│   ├── dataset-api/
│   ├── eval-service/
│   ├── alert-service/
│   └── web-ui/
├── k8s/
│   ├── base/
│   │   ├── security/ (rbac, istio-security, network-policies)
│   │   └── *.yaml
│   └── overlays/
│       ├── local/
│       └── gke/ (kustomization + HPA eval-service)
├── scripts/
│   ├── deploy-gke.sh
│   ├── generate-tls.sh
│   ├── verify-cluster.sh
│   ├── security-audit.sh
│   └── cleanup-gke.sh
└── docs/rapport-mlsd.md
```

## CI/CD et publication Docker Hub

Configurer deux secrets dans le depot GitHub (`Settings > Secrets and variables > Actions`) :
- `DOCKERHUB_USERNAME` : nom d'utilisateur Docker Hub
- `DOCKERHUB_TOKEN` : Personal Access Token Docker Hub (droit Read & Write)

A chaque push sur `main`, GitHub Actions lance les tests unitaires + gRPC, audite `k8s/base` avec Trivy et Kubescape, construit les 4 images Docker, scanne leurs CVEs avec Trivy puis publie les tags `v1.0.0`, `sha-<commit>` et `latest` sur Docker Hub.

## Deploiement sur Google Cloud (GKE) via Cloud Shell

Depuis Google Cloud Shell :

```bash
git clone https://github.com/hettalmicipssa-boop/projet-prog-dist-mlsd.git
cd projet-prog-dist-mlsd

export PROJECT_ID="<votre-project-id-gcp>"
export DOCKERHUB_USER="<votre-utilisateur-dockerhub>"
export ZONE="europe-west1-b"

bash scripts/deploy-gke.sh
```

Verifier ensuite le cluster, le RBAC, Istio mTLS, HTTPS et Redis :

```bash
bash scripts/verify-cluster.sh
bash scripts/security-audit.sh
```

Pour supprimer le cluster et eviter de consommer du credit GCP apres les tests :

```bash
bash scripts/cleanup-gke.sh
```

## Execution locale (tests et Docker Compose)

Tests unitaires Python (depuis la racine du depot, avec Python 3.12+) :

```bash
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. proto/evaluation.proto
PYTHONPATH=".:services/eval-service" pytest -v services/eval-service/tests
PYTHONPATH=".:services/dataset-api" pytest -v services/dataset-api/tests
PYTHONPATH="services/alert-service" pytest -v services/alert-service/tests
```

Si Docker est disponible en local, toute la pile peut aussi etre lancee avec :

```bash
docker compose up --build
```

L'interface est alors accessible sur `http://localhost:8080`.
