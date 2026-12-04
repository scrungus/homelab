# ARC registry readiness review

The registry Deployment, ingress, DNS and certificate are in GitOps. The single active k3s server reads the root-owned node file `/etc/rancher/k3s/registries.yaml`. This repository contains no provisioning declaration for that file. Confirm the node owner's provisioning source before editing it. On December 4 the registry.lab mirror used HTTP, with TLS verification disabled in the host config. Running workloads already reference this host, some with an Always pull policy.

## Proposed node-owner change

Merge only these entries into the existing node config during an approved maintenance window. Preserve other mirrors and settings. Use the verified public cert-manager root in a root-owned file dedicated to this registry; keep private keys out of the bundle.
    
```yaml
mirrors:
  registry.lab:
    endpoint:
      - https://registry.lab
configs:
  registry.lab:
    tls:
      ca_file: /etc/rancher/k3s/registry-trust/registry.lab-ca.pem
      insecure_skip_verify: false
```

The verified public root came from the Ready CertificateRequest homelab-root-cert-11 in cert-manager. Its SHA-256 fingerprint is 07:13:85:F5:CF:AA:C8:6F:14:9B:81:4B:2D:A6:C5:AC:49:D8:F9:77:19:D1:4F:DA:24:90:93:83:34:E0:DC:BC. It expires January 13, 2027. For rotation, verify the issuer, CA constraints and new fingerprint through the owner’s trusted provisioning channel. Stage overlapping public roots, verify the ingress chain and hostname, then retire the prior root after all dependent certificates rotate. Check expiry before the next renewal window.

Before rollout, save the current node config and bundle with their permissions, record node health and affected image consumers, and confirm the registry serves a known manifest over verified HTTPS. Schedule the required k3s restart with the node owner; single-node API availability and subsequent image pulls are affected. Verify node readiness, existing consumers and an actual runtime pull by approved digest. Stop if the runtime does not use verified HTTPS. If recovery requires restoring the saved configuration and restarting k3s, keep ARC on its explicit offline import path; the previous HTTP configuration does not meet the registry acceptance test.

## Publisher gate

The deployed registry:2 has a data volume, default entrypoint, and no configured auth environment, auth mount or ingress auth middleware. Anonymous verified HTTPS catalog and manifest reads succeeded. No write was attempted. Repository naming and digest pinning do not grant repository-scoped write authorization.

The narrowest immediate option is owner-curated import of reviewed artifacts. For routine delegated publishing, first identify an existing authorized repository-scoped token issuer; none is demonstrated by this deployment. Otherwise seek separate approval for a scoped publisher/access-control design, including direct service access as well as ingress, and credential provisioning outside worker pods. Grant push only to the named ARC repositories and test denied writes elsewhere. Basic authentication alone does not scope writes per repository. Do not distribute a shared registry writer or use unauthenticated upload as a readiness test. Continue to pin manifests by digest in GitOps.
