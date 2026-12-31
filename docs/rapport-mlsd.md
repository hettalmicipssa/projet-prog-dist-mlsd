# Mini-rapport de projet — Architecture Distribuee & Cloud (Master MLSD)

- **Etudiant** : Micipssa Hettal
- **Formation** : Master MLSD
- **Depot GitHub** : `https://github.com/hettalmicipssa/projet-prog-dist-mlsd`
- **Images Docker Hub** : `https://hub.docker.com/u/micipssahettal`
- **Date** : Decembre 2026 / Janvier 2027

---

## 1. Objectif et choix du sujet

Plutot que de reprendre l'exemple de location de vehicules vu en TP, j'ai choisi de concevoir **MLBench**, une plateforme legere de gestion de jeux de donnees et d'evaluation de modeles de Machine Learning, directement en lien avec le Master MLSD.

L'application permet :
1. d'importer des datasets CSV (ou de charger trois jeux de donnees exemples : classification multi-classes, classification binaire bruitee et regression) ;
2. de lancer des entrainements et evaluations `scikit-learn` via un microservice dedie en **gRPC** ;
3. de persister les donnees dans **PostgreSQL** et de sauvegarder les fichiers CSV et rapports JSON sur un **volume persistant Kubernetes (PVC)** ;
4. de tracer l'activite et declencher des alertes de sous-performance de maniere asynchrone via une **liste d'evenements Redis** ;
5. d'acceder au tout depuis une interface web derriere une **Gateway Istio en HTTPS** dans un cluster **Kubernetes securise**.

---

## 2. Architecture microservices

L'application comprend 4 microservices applicatifs et 2 composants d'infrastructure dans le namespace `mlbench` :

| Composant | Technologie | Role | Protocole / Port |
| :--- | :--- | :--- | :--- |
| `web-ui` | Nginx unprivileged + HTML/CSS/JS | Interface utilisateur | HTTP `8080` |
| `dataset-api` | Python / FastAPI / SQLAlchemy | Gestion datasets, orchestration evals, rapports PVC | REST `8000` |
| `eval-service` | Python / gRPC / `scikit-learn` | Calcul des modeles et metriques ML | gRPC `50051`, health `8081` |
| `alert-service` | Python / FastAPI / Worker Redis | Consommation des evenements et detection d'alertes | HTTP `8001`, Redis `BRPOP` |
| `postgres` | PostgreSQL 16 (`StatefulSet`) | Persistance relationnelle (`datasets`, `evaluations`, `audit_events`) | TCP `5432` |
| `redis` | Redis 7.4 | File d'evenements (`mlbench:events`) | TCP `6379` |

Choix technique note lors de la conception sur GKE : les volumes `ReadWriteOnce` sur GKE ne pouvant pas etre montes en ecriture par deux pods sur des noeuds differents, `dataset-api` gere le PVC `/data` (CSV et rapports JSON) et transmet le contenu CSV dans le message Protobuf `EvalRequest` a `eval-service`.

---

## 3. Progression par paliers du sujet

### 3.1 Premier service, Docker, Docker Hub et Kubernetes (10/20)
- Service `dataset-api` developpe avec FastAPI, tests unitaires `pytest` sur base SQLite en memoire (`sqlite:///:memory:`).
- Dockerfiles multi-stages (`python:3.12-slim`, utilisateur non-root UID `10001`).
- Publication automatisee des 4 images versionnees (`v1.0.0`, `sha-...`) sur Docker Hub via GitHub Actions.

> **[CAPTURE A INSERER 1 : Page Docker Hub montrant les 4 depots `mlbench-dataset-api`, `mlbench-eval-service`, `mlbench-alert-service`, `mlbench-web-ui`]**

> **[CAPTURE A INSERER 2 : Pipeline GitHub Actions vert (jobs `test`, `security-scan-k8s`, `build-scan-push`)]**

### 3.2 Gateway Istio et routage (12/20)
- `Gateway` Istio (`mlbench-gateway`) exposant HTTPS sur le port 443 avec redirection automatique du port 80 vers 443.
- `VirtualService` (`mlbench-routes`) repartissant `/api` vers `dataset-api`, `/events` vers `alert-service` et `/` vers `web-ui`.

### 3.3 Deuxieme service et communication gRPC (14/20 + bonus gRPC)
- Contrat `proto/evaluation.proto` exposant `EvaluateModel`, `ListAlgorithms` et `HealthCheck`.
- `dataset-api` interroge `eval-service` en gRPC pour lister les algorithmes disponibles et executer l'evaluation sur un split train/test.
- Test unitaire de bout en bout sur un vrai serveur gRPC en loopback (`services/eval-service/tests/test_grpc_server.py`).

> **[CAPTURE A INSERER 3 : Onglet "Evaluations (gRPC)" de l'interface web montrant un run `random_forest` sur `iris_benchmark`, les metriques, la matrice de confusion et le graphique comparatif]**

### 3.4 Troisieme service et architecture evenementielle avec Redis (15/20)
- `dataset-api` pousse des evenements JSON (`DATASET_UPLOADED`, `DATASET_DELETED`, `EVALUATION_STARTED`, `EVALUATION_COMPLETED`) via `LPUSH mlbench:events`.
- `alert-service` consomme la liste en continu via `BRPOP mlbench:events`, archive les messages traites dans `mlbench:events:processed` et genere automatiquement une alerte `LOW_PERFORMANCE_ALERT` lorsque le score est inferieur a `0.78` (par exemple sur le dataset bruite `telecom_churn_noisy`).
- Verification egalement realisee en ligne de commande avec `redis-cli LPUSH` et `LLEN`.

> **[CAPTURE A INSERER 4 : Onglet "Evenements & Alertes (Redis)" affichant les evenements et une alerte `LOW_PERFORMANCE_ALERT` en rouge]**

> **[CAPTURE A INSERER 5 : Terminal montrant le test `redis-cli LPUSH` et la recuperation de l'alerte via `curl -sk https://localhost:8443/events/alerts`]**

### 3.5 Base de donnees PostgreSQL et Volume Kubernetes (16/20)
- PostgreSQL 16 deploye en `StatefulSet` avec `volumeClaimTemplates` (2Gi) et identifiants stockes dans un `Secret` Kubernetes (`postgres-secret`), generes dynamiquement au deploiement.
- Volume persistant `mlbench-data-pvc` (1Gi) monte sur `/data` dans `dataset-api` pour stocker durablement les fichiers CSV uploades et les rapports JSON telechargeables via `/api/evaluations/{id}/report`.

> **[CAPTURE A INSERER 6 : Sortie de `kubectl get pods,svc,pvc -n mlbench -o wide` montrant les pods `2/2 Running` (conteneur + sidecar Istio) et les deux PVC en etat `Bound`]**

### 3.6 Securisation du cluster (18/20)
- **RBAC Kubernetes** : `ServiceAccount` dedie par service (`automountServiceAccountToken: false`), plus `Role`/`RoleBinding` en lecture seule pour `mlbench-observer-sa`. Verification par `kubectl auth can-i`.
- **Service Mesh Istio** :
  - `PeerAuthentication` en mode `STRICT` imposant le chiffrement mTLS entre tous les pods.
  - `AuthorizationPolicy` en mode `deny-all` par defaut + autorisations par identite SPIFFE (seul `dataset-api-sa` peut appeler `eval-service` en gRPC ; seuls `dataset-api-sa` et `alert-service-sa` accedent a PostgreSQL et Redis).
- **NetworkPolicies** : `default-deny-ingress` + regles par pod/port (cluster GKE cree avec `--enable-network-policy`).
- **HTTPS** : terminaison TLS 1.2+ sur la Gateway avec Secret TLS dans `istio-system` et redirection HTTP -> HTTPS.
- **Durcissement conteneurs & controle securite** : `runAsNonRoot: true`, `readOnlyRootFilesystem: true`, `capabilities.drop: ["ALL"]`, scans **Trivy** (manifests + images) et **Kubescape** (framework NSA) integres dans la CI et dans `scripts/security-audit.sh`.

> **[CAPTURE A INSERER 7 : Sortie de `scripts/verify-local-k8s.sh` montrant RBAC (`can-i`), absence de token API K8s dans le pod applicatif, requetes HTTPS TLS sur le port 8443 et `istioctl x describe pod` confirmant mTLS STRICT]**

> **[CAPTURE A INSERER 8 : Resultat des scans de securite Trivy et Kubescape dans GitHub Actions]**

### 3.7 Interface Front-end et preparation Cloud (18–20/20)
- Interface web responsive (`web-ui`) sans dependance externe, affichant l'etat temps reel des microservices, l'apercu des CSV, la matrice de confusion et les alertes Redis.
- Deploiement complet valide sur cluster Kubernetes local (`kind` + Istio) via Kustomize (`k8s/overlays/local`) et script reproductible (`scripts/deploy-local-k8s.sh`). Un overlay GKE (`k8s/overlays/gke` avec `HorizontalPodAutoscaler`) et le script `scripts/deploy-gke.sh` sont egalement prets dans le depot.

> **[CAPTURE A INSERER 9 : Interface `web-ui` ouverte dans le navigateur (onglet Datasets + apercu CSV)]**

---

## 4. Activite Google Labs (captures individuelles)

> **[CAPTURE A INSERER 10 : Capture d'ecran de la page d'activite / profil Google Cloud Skills Boost (Google Labs) de Micipssa Hettal]**

---

## 5. Bilan et difficultes rencontrees

- **Compatibilite Istio mTLS `STRICT` et probes kubelet** : ajout d'un endpoint HTTP `/health` leger (port 8081) sur `eval-service` pour garantir la reecriture des probes par le sidecar Istio tout en exposant le service metier en gRPC sur le port 50051.
- **Stockage PostgreSQL sur GKE** : utilisation de `PGDATA=/var/lib/postgresql/data/pgdata` pour eviter le conflit d'initialisation lie au dossier `lost+found` des disques ext4 GKE, et execution en UID `70` (utilisateur `postgres` de l'image Alpine) avec `readOnlyRootFilesystem: true`.
- **Isolation Zero-Trust** : combinaison de `NetworkPolicy` (niveau L3/L4) et d'`AuthorizationPolicy` Istio (niveau L7 SPIFFE) tout en gardant `automountServiceAccountToken: false` sur les conteneurs applicatifs (le sidecar Istio utilisant son propre token projete `istio-token`).
- **Resolution DNS gRPC sous Kubernetes/Istio** : le client Python `grpcio` (resolveur `c-ares` par defaut) provoquait un `DEADLINE_EXCEEDED` sur les noms courts ; le passage a `GRPC_DNS_RESOLVER=native` avec le FQDN `eval-service.mlbench.svc.cluster.local:50051` a resolu le probleme.
