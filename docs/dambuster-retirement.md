# Dambuster retirement review

**Status, 2026-12-02:** The two routes and dedicated Certificate were removed at 09:10 UTC after approval. The application Deployments were subsequently scaled to zero; PostgreSQL remains ready. The homelab repository and its Argo Applications contain no Dambuster deployment. Helm listed no release in the namespace. The original deployment pipeline remains unidentified and could recreate resources.

## Completed ingress retirement

In namespace `dambuster-dev`, the following objects were removed after rechecking names, UIDs, ownership and specifications:

| Kind | Name | Effect |
| --- | --- | --- |
| IngressRoute (traefik.io) | dambuster-ingress | Removes the application route to dambuster-nginx. |
| IngressRoute (traefik.io) | dambuster-ingress-http-redirect | Removes the corresponding HTTP redirect. |
| Certificate (cert-manager.io) | dambuster-dambuster-certificate | Stops issuance for this certificate. |

The application route was the only observed consumer of the certificate target among namespace Ingresses, Traefik HTTP/TCP routes and workloads. Neither route nor the Certificate has an owner reference. cert-manager manages certificate status and dependent resources. Normal garbage collection can remove its CertificateRequest, Order, Challenge and solver resources. Allow the Challenge finalizer to complete.

At 09:10 UTC both routes, the Certificate, its CertificateRequest, Order and Challenge were absent. The solver Pod, Service and Ingress were also absent. Recheck for recreation after the original deployment pipeline is identified.

## Storage and scope

Retain the namespace, workloads, PostgreSQL StatefulSet, all six PVCs and their PVs. Four bound volumes use the Delete reclaim policy. The PostgreSQL bound volume uses Retain and the second PostgreSQL claim is pending. Leave DNS, TLS Secrets, shared issuers, middleware and cluster services untouched. The first stage withdrew ingress and issuance.

Verification found five bound claims with their PVs, one pending claim, the PostgreSQL StatefulSet, all 15 application Services, the redirect middleware and the shared Traefik Service. Immediately after ingress retirement all 12 Deployments retained their desired counts. Nine have writable PVC mounts, including segment or transcript writers. Their manifests expose no pre-stop drain hook, and safe shutdown of in-flight writes has not been established.

## Partial compute shutdown

At 09:24 UTC, `dambuster-frontend` and `dambuster-pot-provider` had each scaled from one replica to zero, and their pods had terminated. Both had no volume mounts or established TCP connections at preflight. Their Deployment and Service objects remain available for rollback to one replica each.

Tilt pod-template labels indicate prior Tilt involvement. The host showed no running Tilt process or matching system service during the check. The original Tiltfile and any off-host producer remain unidentified. The routes and Certificate were still absent. PostgreSQL was ready, all six claims remained, and five PVs remained bound.

## Completed compute shutdown

At 09:30 UTC all 12 Deployments had zero desired replicas and their pods had terminated. The nginx Service exposed the RTMP intake by NodePort. The remaining application Services were ClusterIP. Intake and workers showed no established TCP connections or increase in sampled container write counters before scale-down. The database API was stopped after the workers. PgBouncer had no established inbound connection on its service port when it was stopped. Each stage used normal pod termination.

| Stage | Deployments and prior desired replicas |
| --- | --- |
| Frontend and provider | dambuster-frontend (1), dambuster-pot-provider (1) |
| Intake | dambuster-nginx (1), dambuster (3), dambuster-socketserve (1), dambuster-stream (2) |
| Workers | dambuster-chat (1), dambuster-clip (2), dambuster-swarm (1), dambuster-transcribe (1) |
| Database clients | dambuster-db-api (1), then dambuster-pgbouncer (1) |

Only the ready PostgreSQL pod and the completed initialization Job pod remained. Both IngressRoutes and the Certificate remained absent. All 15 Services, six claims (five bound, one pending) and five bound PVs remained. The Deployment objects retain their pod templates for rollback. An unidentified off-host producer could reapply the previous replica counts.
