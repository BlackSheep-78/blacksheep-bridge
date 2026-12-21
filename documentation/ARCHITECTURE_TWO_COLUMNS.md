# Bridge architecture decision — 19 December 2026

## Two columns in one repository

**Left: stable external communication.** This layer communicates with ChatGPT plugins and other clients, routes requests and responses, and controls exactly three access gates:

1. **Entry:** which users may authenticate and connect.
2. **Discovery:** which toolboxes (groups of tools) each user may see.
3. **Use:** which toolboxes each user may invoke. Discovery does not itself authorize invocation.

The left side must not implement file operations, per-file permissions, rename concurrency logic, or tool-specific business rules. Keep the exposed interface and contracts stable to avoid unnecessary client refreshes.

**Right: evolving internal execution.** This layer implements operations and their detailed permissions (read, write, modify, delete, execute), validation, filesystem boundaries, and concurrency safety. It can change independently of the external interface.

## Current permission policy

During the present single-team development phase, detailed right-side permissions are deliberately permissive for users who passed the left-side gates. This is a temporary policy, not a removal of the authorization architecture. Provide a clear extension point for fine-grained permissions later. Permissive authorization never disables mechanical safety checks, path confinement, or race protection.

## A36 ownership and acceptance

A36's rename race belongs in the right-side file service (`services/file_access.py`), not the communication layer. A36 is complete only after the replacement race is corrected and its regression tests pass in DEV. Keep LIVE unchanged unless deployment is separately approved.

## Change control

Before modifying the left side, ask whether the requirement truly concerns entry, toolbox discovery, or toolbox use. Otherwise implement it on the right side. Changes to internal operations should not require modifying external tool names or schemas unless the public contract intentionally changes.
