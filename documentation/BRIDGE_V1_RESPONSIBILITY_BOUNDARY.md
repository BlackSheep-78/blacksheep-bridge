# Bridge v1 Responsibility Boundary

## Purpose

Bridge is a transport and access-control layer between an authorized user/client and capabilities available on the server.

Bridge should remain generic. It must not duplicate the configuration, policy, credentials, or normal behavior of the underlying server tools it invokes.

## General boundary

Bridge is responsible for:

- authenticating the caller;
- applying Bridge ACLs;
- determining which projects and capabilities the caller may access;
- exposing through discovery only the projects and capabilities the caller is allowed to use;
- forwarding permitted operations to the relevant server-side capability;
- returning the capability's result to the caller in the Bridge API format.

Bridge is not responsible for reproducing the internal configuration or operational rules of the underlying capability.

Once Bridge has established that a caller may use a capability, the underlying tool and server environment remain responsible for that capability's normal execution rules.

This document is intentionally incremental. Additional capability boundaries will be added as Bridge v1 is developed.

## Firm architecture decision  19 December 2026

The Blacksheep Bridge repository contains **two distinct columns** with different change frequencies.

**Left column  stable external communication boundary.** This is the interface contacted by ChatGPT plugins and other external clients. It authenticates users, controls which users may connect, controls which sections or groups of tools each user can discover and connect to, routes requests and returns responses. For now, access is restricted to our authorized users. Keep this interface minimal and stable; do not put file-operation rules or detailed server permissions here. Changes to this column may require external integration maintenance, so avoid changing its exposed contract unnecessarily.

**Right column  evolving internal execution system.** This executes authorized operations on the server, owns fine-grained operational permissions, validation, filesystem safety, concurrency behavior and tool-specific rules. Detailed permissions can remain broadly permissive during our current single-team development phase, but mechanical safety checks must remain effective. Most implementation changes belong here.

**Compatibility rule.** Update internal tools without changing the external tool names, schemas or communication contract whenever possible. A stable contract reduces client-side refresh or reconfiguration; it does not guarantee that every client will refresh its discovery automatically.

**A36 application.** Rename-race protection and its tests belong in the right-column file-operation implementation (`services/file_access.py`), within the same repository. The left column should continue authenticating, exposing allowed tool groups and forwarding requests; it must not absorb rename logic. A36 is not complete until the file-operation fix is verified.

This is the agreed architecture boundary for subsequent work. Revisit it explicitly before introducing a change that crosses columns.

## Git boundary

For Git operations, Bridge has one authorization responsibility:

> Decide whether the caller is allowed to access the Git capability for the relevant project.

If the caller is not allowed to use Git:

- Git operations must not be exposed through discovery for that caller;
- Bridge must reject attempts to invoke that capability.

If the caller is allowed to use Git:

- Bridge forwards the requested Git operation;
- Git executes using the repository and server environment;
- Bridge does not require or reproduce Git configuration that belongs to the server environment.

The following belong to Git and/or the server environment, not Bridge:

- Git author identity (`user.name`, `user.email`);
- Git credentials and SSH configuration;
- remotes;
- repository configuration;
- branch rules and normal Git behavior;
- Git's own validation and execution errors.

An explicit override may be forwarded when a Git operation intentionally supplies one, but Bridge must not require such an override merely because Git itself can obtain the value from its configured environment.

## Results and errors

The underlying capability owns its execution result.

For Git, Git produces its normal output, error output, and exit/result status. Bridge returns that result to the caller.

Bridge may wrap the result in its API response format, but it should not reinterpret an ordinary Git execution error as a new Bridge policy decision.

Bridge policy errors and underlying-tool errors should remain distinguishable.

## Design rule

Before adding a new validation or requirement to Bridge, ask:

1. Is this deciding whether the caller may access a Bridge-exposed capability?
2. Or is this a normal configuration/rule of the underlying server tool?

If it is the first, it belongs in Bridge.

If it is the second, it belongs to the underlying tool or server environment.

This boundary keeps Bridge finite, generic, and reusable instead of making every repository or server requirement a new Bridge feature.
