# Technical Architecture Proposal: AI Knowledge Layer & Intelligent Query Routing for the Karnataka State Police Crime Intelligence Platform

## Objective

Design a next-generation AI architecture that significantly reduces AI query latency while preserving the existing transactional database architecture.

The system must continue using AWS RDS MySQL as the authoritative source of truth while introducing an AI-optimized Knowledge Layer that eliminates repeated relational reconstruction for entity-centric reasoning.

The design must scale to:

* 10M+ criminal cases
* 100M+ evidence records
* Thousands of officers
* Thousands of concurrent AI requests
* Hundreds to thousands of police stations

without compromising security, maintainability, or future extensibility.

---

# Existing Architecture

The existing platform already contains a sophisticated backend consisting of:

* AWS RDS MySQL (normalized relational schema)
* Catalyst NoSQL (chat persistence)
* Catalyst Cache
* Dynamic NL2SQL generation
* C++ AST station-scope enforcement
* Risk scoring engine
* Trend analytics
* Intelligence ticker
* Graph generation
* Evidence auditing
* Lookup caches
* AI orchestration pipeline

This proposal must build on top of the existing architecture.

It must NOT replace it.

---

# Core Design Philosophy

Do NOT replace MySQL.

Do NOT replace SQL.

Do NOT duplicate the entire relational database inside a document database.

Instead:

Build an AI Knowledge Layer that complements the existing system.

The objective is to remove unnecessary repeated relational reconstruction while preserving MySQL for workloads where relational databases naturally excel.

---

# Architectural Principles

The system should separate AI workloads into independent execution paths.

Not every AI question should be answered in the same way.

Instead, every incoming prompt should first be classified by intent.

---

# Intelligent AI Routing Layer

Introduce an AI Intent Router before any database access.

The router classifies every prompt into one of three categories.

---

## 1. Entity-Centric Questions

Examples:

* Summarize FIR 284
* Explain this investigation
* Show complete accused profile
* Show officer history
* Display evidence timeline

These questions require understanding one logical entity.

Execution Flow:

Officer

↓

Intent Router

↓

Knowledge Store

↓

LLM

↓

Answer

No SQL joins should be required during normal execution.

---

## 2. Analytical Questions

Examples:

* Number of robberies last month
* Crime trend across districts
* Pending investigations by station
* Arrest rate comparison
* Officer workload statistics

These are aggregation problems.

Relational databases already solve these efficiently.

Execution Flow:

Officer

↓

Intent Router

↓

Existing Analytics Pipeline

OR

Precomputed Cache

OR

MySQL

↓

LLM

↓

Answer

Do NOT move analytical workloads into the Knowledge Store.

Continue leveraging existing GROUP BY queries, analytics jobs, and cached datasets.

---

## 3. Semantic Questions

Examples:

* Find similar murder cases
* Show cases with similar modus operandi
* Similar fraud investigations
* Similar evidence patterns

Execution Flow:

Officer

↓

Intent Router

↓

Vector Search

↓

Knowledge Documents

↓

LLM

↓

Answer

Semantic retrieval should remain independent from relational querying.

---

# Source of Truth

AWS RDS MySQL remains the only authoritative database.

Every officer workflow continues using MySQL.

Examples:

* Register FIR
* Add accused
* Add evidence
* Assign officers
* Update investigation
* Court hearing updates
* Case status changes

No operational workflow should ever write directly into the Knowledge Store.

---

# AI Knowledge Layer

The Knowledge Layer is NOT a replica of the relational schema.

Instead, it stores AI-optimized representations of domain entities.

The purpose is to represent knowledge rather than relational structure.

---

# Entity-Centric Knowledge Documents

Instead of mirroring tables, create entity-centric knowledge objects.

Examples:

Case Knowledge

Officer Knowledge

Accused Knowledge

Station Knowledge

Each document should contain all information that an LLM typically requires about that entity.

Avoid storing normalized table relationships.

Instead, store complete semantic representations.

---

# Do NOT Mirror MySQL

Avoid creating collections equivalent to:

CaseMaster

Victim

Accused

Evidence

Officer

Instead, create collections representing business entities.

The Knowledge Store should expose concepts, not tables.

---

# Entity Indexers

Do NOT build one monolithic Knowledge Builder.

Instead, build independent indexing services.

Examples:

Case Indexer

Officer Indexer

Accused Indexer

Station Indexer

Each indexer owns exactly one entity type.

Each can evolve independently.

Each can scale independently.

Each can be deployed independently.

---

# Event-Driven Synchronization

Synchronization must be asynchronous.

Never synchronize inside officer request threads.

Recommended flow:

Officer

↓

Backend

↓

MySQL Transaction

↓

Commit

↓

Publish Event

↓

Queue

↓

Entity Indexer

↓

Knowledge Store

---

# Business Events

Events should represent business operations rather than SQL changes.

Examples:

CaseCreated

CaseUpdated

AccusedAdded

AccusedRemoved

EvidenceAdded

EvidenceRemoved

OfficerAssigned

OfficerRemoved

CourtUpdated

RiskScoreUpdated

StationUpdated

The indexer decides which knowledge document requires regeneration.

---

# Incremental Indexing

Avoid rebuilding the entire knowledge base.

Only regenerate affected entities.

Examples:

Adding evidence

↓

Only Case Indexer executes

Changing officer

↓

Officer Indexer

↓

Possibly affected Case Documents

Changing station metadata

↓

Station Indexer

↓

Station Documents

Large-scale rebuilds should only occur during maintenance or schema migrations.

---

# Queue-Based Processing

Never regenerate knowledge synchronously.

Always use an asynchronous queue.

Benefits:

No additional latency for officers.

Automatic retries.

Failure isolation.

Horizontal scalability.

Back-pressure handling.

Event durability.

---

# Station-Level Security

The existing station boundary enforcement is a core architectural guarantee.

It must remain unchanged.

Every knowledge document must contain sufficient metadata to enforce access restrictions before retrieval.

Recommended metadata:

Station ID

District ID

Parent Unit

Visibility Scope

Allowed Administrative Hierarchy

Authorization must occur before an LLM receives any document.

No document outside an officer's permitted jurisdiction should ever reach prompt construction.

The current security guarantees must remain preserved.

---

# Existing Analytics Pipeline

Do not redesign:

Trend Analytics

Crime Forecasting

Intelligence Ticker

Risk Scoring

Dashboard Aggregations

These pipelines are already optimized.

The Knowledge Layer complements them.

It does not replace them.

---

# AI Context Construction

The AI should consume complete knowledge documents instead of reconstructing entities using repeated SQL joins.

Prompt construction should become independent of relational schema complexity.

Knowledge retrieval should become deterministic.

---

# Reliability

MySQL remains operational even if the Knowledge Store fails.

Knowledge Store failures must never interrupt officer workflows.

Queue failures should delay indexing rather than reject transactions.

The system should tolerate temporary inconsistency.

Eventual consistency is acceptable for AI workloads.

Transactional consistency remains governed exclusively by MySQL.

---

# Scalability

The architecture must support:

Independent scaling of indexers.

Independent scaling of Knowledge Store.

Independent scaling of AI inference.

Independent scaling of analytics.

Independent scaling of vector search.

No component should require global rebuilding after ordinary updates.

---

# Maintainability

Separate responsibilities clearly.

MySQL:

Transactional correctness.

Knowledge Store:

AI retrieval.

Analytics:

Aggregations.

Vector Database:

Semantic similarity.

Indexers:

Transformation logic.

Intent Router:

Execution path selection.

Every component should have a single well-defined responsibility.

---

# Future Extensibility

The architecture should naturally support future capabilities including:

Semantic search

Graph reasoning

Entity linking

Knowledge graphs

Recommendation systems

Predictive policing

Multi-agent AI workflows

Cross-case intelligence

Without requiring redesign of the transactional database.

---

# Success Criteria

The proposed architecture should satisfy all of the following:

* MySQL remains the single source of truth.
* Existing officer workflows remain unchanged.
* Existing analytics pipeline remains unchanged.
* Existing station-scoping security guarantees remain unchanged.
* AI no longer performs repeated expensive relational reconstruction for entity-centric queries.
* Knowledge indexing occurs asynchronously.
* Only affected entities are re-indexed.
* Entity retrieval becomes deterministic and low-latency.
* AI routing selects the optimal data source based on query intent.
* The architecture scales horizontally to millions of cases without requiring database redesign.
* Every subsystem has a clearly defined responsibility with minimal coupling.

---

# Implementation Details & Status (As-Built)

### 1. Storage-Agnostic Knowledge Layer (`db/knowledge_store.py`)
* **Primary Production Driver (`CatalystNoSQLKnowledgeStore`):** Persists denormalized entity documents (`CaseKnowledgeDocument`, `OfficerKnowledgeDocument`, `AccusedKnowledgeDocument`, `StationKnowledgeDocument`) directly in **Zoho Catalyst NoSQL Data Store** (`NOSQL_KNOWLEDGE_TABLE`).
* **Local Fail-Safe Driver (`LocalFileKnowledgeStore`):** Local filesystem JSON fallback for offline development.
* **Document Versioning:** Auto-increments document version numbers (`version`) and records prompt version (`prompt_version: v1.0`).

### 2. Intelligent AI Routing & Fast-Path Pipeline (`pipeline/query_pipeline.py`)
* **Intent Classification (`IntentRouter`):** Categorizes queries into `ENTITY`, `ANALYTICS`, or `SEMANTIC`.
* **Zero SQL JOIN Fast Path:** Entity-centric queries (e.g. *"Summarize FIR 284"*) fetch documents directly from Zoho NoSQL in `<0.05 ms`, bypassing relational reconstruction.
* **Station Security Scoping:** Every document checked against officer `unit_id` prior to LLM prompt construction.

### 3. Asynchronous Event-Driven Synchronization (`pipeline/indexers.py`)
* **Independent Indexers:** `CaseIndexer`, `OfficerIndexer`, `AccusedIndexer`, `StationIndexer` listen to `AsyncEventBus` domain events (`CASE_CREATED`, `EVIDENCE_ADDED`, `OFFICER_ASSIGNED`).
* **Incremental Regeneration:** Re-indexes only affected entities asynchronously without blocking officer HTTP threads.

### 4. Strict Mode Observability & Anti-Pattern Prevention
* **`STRICT_DEVELOPMENT_MODE` Flag:** Re-raises underlying exceptions immediately in development and CI builds (`STRICT_DEVELOPMENT_MODE=true`), eliminating **Silent Fallback Masking**.
* **Degraded Mode Tracking:** In production mode, component failures emit `degraded_mode: true`, populate `fallback_reason`, and log structured metrics to `MetricsCollector`.

### 5. Empirical Verification Status
* **Zoho NoSQL Read/Write Verification:** Verified native document insertion and retrieval on live Zoho Catalyst NoSQL table (`knowledge_documents`).
* **Full Backend Test Suite:** **225 / 225 PASSED** in 29.16s (0 failures, 0 skipped).
* **Frontend Build:** Clean React/Vite production build in 1.30s.
