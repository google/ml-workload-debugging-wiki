---
title: Proxy Connection Failed
type: symptom
internal_only: false
tags: [tpu, pathways, training]
created: 2026-06-11
updated: 2026-11-23
---


## Symptom signature

The JAX client hangs, times out, or immediately rejects connection to the
Pathways IFRT proxy (`grpc://<proxy>:29000` or `:38681`):

```text
RuntimeError: Unable to initialize backend 'proxy': UNAVAILABLE: Unable to establish connection to ifrt_proxy server, please check provided address 'grpc://...'; detailed error: DNS resolution failed for ...: C-ares status is not ARES_SUCCESS qtype=A ...
```

Or a session conflict / protocol mismatch during `ifrt_proxy.get_client`:

```text
RuntimeError: Unable to initialize backend 'proxy': CANCELLED: Connection to IFRT proxy server was terminated: CANCELLED: Cancelled
```

```text
RuntimeError: Unable to initialize backend 'proxy': INVALID_ARGUMENT: IFRT Proxy client and server failed to agree on the protocol version; supported versions: client = [1, 1], server = [3, 14]
```

Or an ALTS handshake failure on startup from a GKE Workload Identity pod or
non-GCP client:

```text
E0000 ... alts_tsi_handshaker.cc:...] Alts handshake failed: TSI_INTERNAL_ERROR
RuntimeError: Unable to initialize backend 'proxy': UNAVAILABLE: Unable to establish connection to ifrt_proxy server ... Socket closed
Status 11 from handshaker service: Input frame length is out of range
```

## Triage and Causes

1.  **Proxy server not started or crashed**: Check `pathways-proxy` logs for
    `IFRT proxy server started with status OK` and verify
    `--gcs_scratch_location` bucket exists and is accessible.
2.  **`JAX_BACKEND_TARGET` / DNS misconfiguration**: Verify the proxy service
    hostname or port-forwarding tunnel (`kubectl port-forward`) is active and
    that `JAX_PLATFORMS=proxy` is set.
3.  **VPC / firewall or L4 ILB timeout**: In interactive mode using an internal
    load balancer, verify L4 ILB subsetting is enabled and `timeoutSec` is
    increased to prevent idle gRPC disconnects.
4.  **Single-client session conflict (`CANCELLED`)**: Pathways supports only one
    active interactive client per cluster at a time. Disconnect any other open
    notebook/script, or recreate the Pathways cluster if a previous client
    disconnected uncleanly.
5.  **Protocol version mismatch (`INVALID_ARGUMENT`)**: Align the JAX/MaxText
    client container version with the `pathways-proxy` server image tag
    (`jax-<version>`).
6.  **ALTS handshake failure on GKE Workload Identity pods or non-GCP clients
    (`Alts handshake failed` / `TSI_INTERNAL_ERROR`, `Status 11`, or
    initial-connection `Socket closed`)**: IFRT proxy uses ALTS by default,
    which requires direct access to the Compute Engine VM metadata server. On
    GKE node pools with Workload Identity (`GKE_METADATA`) enabled, pods running
    without `hostNetwork: true` reach the GKE metadata proxy instead of the VM
    metadata server; external non-GCP clients lack the ALTS handshaker entirely.
    Remediate by: (a) running the client on Google Cloud (e.g., colocated in the
    same GKE pod as `pathways-proxy`) or setting `hostNetwork: true` (with
    `dnsPolicy: ClusterFirstWithHostNet`) on the GKE pod spec—noting as a
    security trade-off that `hostNetwork: true` bypasses Workload Identity pod
    isolation (exposing the node's GCE VM metadata server and node IAM
    credentials to all containers in the pod) and can trigger host-port
    collisions (such as Prometheus port `9090`, see [[ifrt-proxy-terminated]]),
    so enable it only on trusted workload pods; or (b) setting
    `IFRT_PROXY_USE_INSECURE_GRPC_CREDENTIALS="true"` on **both** the JAX client
    and `pathways-proxy` container—use only on a trusted network, as this
    disables gRPC encryption and authentication altogether. Note: an
    initial-connection `Socket closed` before any step runs indicates an
    ALTS/startup issue, whereas a mid-run `Socket closed` after steps have
    started is a downstream symptom of a worker or RM crash
    ([[ifrt-proxy-terminated]]).

## Routing

-   [[pathways-cluster-readiness-checks]]
-   [[pathways-cluster-readiness]]

## Connections

-   **Playbooks**:
    -   [[general-ml-debugging]]
    -   [[pathways-debugging-principles]]
-   **Symptoms**:
    -   [[ifrt-proxy-terminated]]
-   **Concepts**:
    -   [[pathways]]
    -   [[pathways-cluster-readiness-checks]]
