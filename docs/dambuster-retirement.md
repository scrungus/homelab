# Dambuster retirement review

**Status, 2026-12-02:** The two routes and dedicated Certificate were removed at 09:10 UTC after approval. Compute remains running. The homelab repository and its Argo Applications contain no Dambuster deployment. Helm listed no release in the namespace. The original deployment pipeline remains unidentified and could recreate resources.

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

Retain the namespace, workloads, PostgreSQL StatefulSet, all six PVCs and their PVs. Four bound volumes use the Delete reclaim policy. The PostgreSQL bound volume uses Retain and the second PostgreSQL claim is pending. Leave DNS, TLS Secrets, shared issuers, middleware and cluster services untouched. This first stage withdraws ingress and issuance only.

Verification found five bound claims with their PVs, one pending claim, the PostgreSQL StatefulSet, all 15 application Services, the redirect middleware and the shared Traefik Service. All 12 Deployments retain their desired counts. Nine have writable PVC mounts, including segment or transcript writers. Their manifests expose no pre-stop drain hook, and safe shutdown of in-flight writes has not been established.
