# Morning Digest

Collects articles each morning, summarizes them into a digest of about 10 minutes' reading, and serves it to a Kindle as an EPUB.

**Status:** in progress. The diagrams show the planned design; the pipeline and catalog code are not written yet.

## How it fits together

```mermaid
flowchart LR
    subgraph GH["GitHub Actions"]
        P["pipeline workflow<br/>every morning"]
        D["deploy workflow<br/>every push to master"]
    end

    subgraph AWS
        S[("S3 bucket<br/>raw/ summary/ digests/")]
        L["Catalog Lambda"]
        K1[("Parameter Store<br/>LLM keys")]
        K2[("Parameter Store<br/>catalog password")]
    end

    W["News sites"] -->|articles| P
    P <-->|text and summaries| M["Gemini API<br/>OpenRouter if it fails"]
    P -->|reads| K1
    P -->|saves each stage| S
    D -->|updates code| L
    L -->|reads| K2
    S -->|lists digests| L
    L <-->|password, then list| R["Kindle"]
    S -->|downloads by temporary link| R
```

The AWS resources are defined with Terraform in a separate private repo. This repo holds the code that uses them.

## Making the digest

The pipeline has three stages. They pass files to each other only through S3, and files expire after 14 days.

```mermaid
sequenceDiagram
    participant C as Collect
    participant S as S3 bucket
    participant M as Summarize
    participant A as Gemini or OpenRouter
    participant B as Build
    C->>C: Fetch articles from news sites
    C->>S: Save articles to raw/
    M->>S: Read raw/
    M->>A: Send article text
    A-->>M: Return summaries
    M->>S: Save summaries to summary/
    B->>S: Read summary/
    B->>B: Make the cover and EPUB, then check it
    B->>S: Publish to digests/
```

## Reading it on the Kindle

The bucket is private and the Kindle has no AWS sign-in, so the catalog Lambda sits in between.

```mermaid
sequenceDiagram
    participant K as Kindle
    participant L as Catalog Lambda
    participant P as Parameter Store
    participant S as S3 bucket
    K->>L: Open the catalog with a password
    L->>P: Read the correct password
    L->>S: List digests/
    L-->>K: Show the last 14 days of digests
    K->>L: Tap a digest
    L-->>K: Redirect to a temporary download link
    K->>S: Download the EPUB
```

## Who can do what

GitHub signs in to AWS with short-lived credentials (OIDC), so no AWS keys are stored here. Each program has its own role:

| Role | Used by | Can do |
|---|---|---|
| Pipeline | `pipeline` workflow | Read and write the bucket, read the LLM keys |
| Deploy | `deploy` workflow | Update the Lambda's code |
| Catalog | The Lambda | Read `digests/` and the catalog password, write its logs |

Pipeline and deploy are separate because the pipeline reads articles from the internet. If a malicious article hijacked it, it still couldn't change the Lambda's code or read the catalog password.
