# Mini-rapport de projet — Architecture Distribuée & Cloud (Master MLSD)

- **Étudiant** : Micipssa Hettal (travail individuel)
- **Formation** : Master MLSD
- **Dépôt GitHub** : `https://github.com/hettalmicipssa/projet-prog-dist-mlsd`
- **Images Docker Hub** : `https://hub.docker.com/u/micipssahettal`
- **Date** : 31 décembre 2026

---

## 1. Objectif et choix du sujet

Plutôt que de reprendre l'exemple de location de véhicules vu en TP, j'ai conçu **MLBench**, une plateforme légère de gestion de jeux de données CSV et d'évaluation de modèles de Machine Learning, directement en lien avec le Master MLSD.

L'application permet :
1. d'importer des datasets CSV (ou de charger trois jeux de données exemples : `iris_benchmark`, `telecom_churn_noisy` et `paris_housing_prices`) ;
2. de lancer des entraînements et évaluations `scikit-learn` via un microservice dédié en **gRPC** ;
3. de persister les données dans **PostgreSQL** et de sauvegarder les fichiers CSV et rapports JSON sur un **volume persistant Kubernetes (PVC)** ;
4. de tracer l'activité et déclencher des alertes de sous-performance de manière asynchrone via une **liste d'événements Redis** ;
5. d'accéder au tout depuis une interface web derrière une **Gateway Istio en HTTPS** dans un cluster **Kubernetes sécurisé**.

---

## 2. Architecture microservices

| Composant | Technologie | Rôle | Protocole / Port |
| :--- | :--- | :--- | :--- |
| `web-ui` | Nginx unprivileged + HTML/CSS/JS | Interface utilisateur | HTTP `8080` |
| `dataset-api` | Python / FastAPI / SQLAlchemy | Gestion datasets, orchestration evals, rapports PVC | REST `8000` |
| `eval-service` | Python / gRPC / `scikit-learn` | Calcul des modèles et métriques ML | gRPC `50051`, health `8081` |
| `alert-service` | Python / FastAPI / Worker Redis | Consommation des événements et détection d'alertes | HTTP `8001`, Redis `BRPOP` |
| `postgres` | PostgreSQL 16 (`StatefulSet`) | Persistance relationnelle (`datasets`, `evaluations`, `audit_events`) | TCP `5432` |
| `redis` | Redis 7.4 | File d'événements (`mlbench:events`) | TCP `6379` |

---

## 3. Progression par paliers et preuves d'exécution

### 3.1 Interface Front-end, REST et stockage PVC (10/20 + 16/20 + Front-end)
![Interface MLBench Datasets](screenshots/01_web_ui_datasets.png)

### 3.2 Communication gRPC et évaluations `scikit-learn` (14/20 + Bonus gRPC)
![Évaluation classification et matrice de confusion](screenshots/02b_eval_classification_cm.png)

![Comparaison des runs et détection sous seuil](screenshots/02c_eval_low_score_comparison.png)

### 3.3 Architecture événementielle avec Redis (15/20)
![Journal des événements et alertes Redis](screenshots/03_redis_events_alerts.jpg)

### 3.4 Déploiement Kubernetes, Gateway Istio et sécurisation (12/20 + 16/20 + 18/20)
![Services ClusterIP, PVC Bound et Istio](screenshots/04_k8s_services_pvc_istio.jpg)

![Pods 2/2 Running, RBAC et HTTPS TLS](screenshots/05_pods_rbac_https.jpg)

![Test redis-cli LPUSH et Istio mTLS STRICT](screenshots/06_redis_cli_and_istio_mtls.jpg)

### 3.5 Docker Hub, CI/CD GitHub Actions et audit Trivy / Kubescape
![Images publiées sur Docker Hub](screenshots/07_docker_hub.png)

![Historique CI/CD GitHub Actions](screenshots/08a_github_actions.jpg)

![Audit Trivy 0 misconfiguration](screenshots/08c_trivy_zero_misconfig.png)

---

## 4. Activité individuelle — Google Labs

![Activité Google Skills / Google Labs](screenshots/09_google_labs.png)

---

## 5. Difficultés rencontrées et solutions

- **Résolution DNS gRPC sous Kubernetes/Istio** : le client Python `grpcio` (résolveur `c-ares` par défaut) provoquait un `DEADLINE_EXCEEDED` sur les noms courts ; le passage à `GRPC_DNS_RESOLVER=native` avec le FQDN `eval-service.mlbench.svc.cluster.local:50051` a résolu le problème.
- **Probes kubelet et Istio mTLS `STRICT`** : ajout d'un endpoint HTTP `/health` léger (port 8081) sur `eval-service` pour garantir la réécriture des probes par le sidecar Istio tout en exposant le service métier en gRPC sur le port 50051.
- **Stockage PostgreSQL et volumes locaux** : utilisation de `PGDATA=/var/lib/postgresql/data/pgdata` (UID 70 sur Alpine) et d'`initContainers` dans l'overlay local `kind`, en conservant `k8s/base` strictement non-root.
- **Pré-chargement des images dans `kind`** : import direct en `linux/amd64` via `ctr` après authentification Docker Hub pour contourner la limite anonyme dans Codespaces et le bug `--all-platforms`.
