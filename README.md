# RAG-PDF-Chat-Multi-Agent-Pipeline

### An Intelligent Multi-Document Question Answering System Powered by Retrieval-Augmented Generation and Multi-Agent AI

\<p align="center">   \<strong>Chat with Your Documents. Retrieve Relevant Context. Generate Reliable Answers.\</strong> \</p>

\<p align="center">   A full-stack AI-powered document intelligence platform that allows users to upload multiple PDF and Word documents, ask natural-language questions, retrieve relevant information, and generate context-aware answers using a sequential multi-agent RAG architecture. \</p>

---

## Table of Contents

1. Project Overview
2. Problem Statement
3. Project Objectives
4. Key Features
5. System Architecture
6. Multi-Agent Architecture
7. RAG Pipeline – End-to-End Workflow
8. Supported Document Formats
9. Multi-Document Intelligence
10. Intelligent Retrieval System
11. LLM Provider Integration
12. Chat Interface and Conversation Management
13. Custom Slash Commands
14. Authentication and Supabase Integration
15. Chat Export – PDF and DOCX
16. Visual Representation and Data Visualization
17. Technology Stack
18. Project Directory Structure
19. Backend Architecture
20. Frontend Architecture
21. Database and Storage Architecture
22. API Documentation
23. Environment Variables
24. Installation and Setup
25. Running the Application
26. Supabase Configuration
27. Testing and Quality Assurance
28. Security Considerations
29. Performance and Optimization
30. Current Limitations
31. Future Enhancements
32. Troubleshooting
33. Contributing
34. License
35. Acknowledgements

---

# 1. Project Overview

**RAG-PDF-Chat-Multi-Agent-Pipeline** is an AI-powered document intelligence platform designed to make information extraction and document-based question answering easier, faster, and more reliable.

Traditional document reading requires users to manually search through lengthy PDFs, Word documents, reports, research papers, and other files to find specific information.

This project addresses that problem by combining:

- Retrieval-Augmented Generation (RAG)
- Large Language Models (LLMs)
- Multi-Agent AI Architecture
- Semantic Search
- Context Optimization
- Document Processing
- Real-Time Response Streaming

Users can upload their documents and interact with them through a conversational interface.

Instead of manually searching through hundreds of pages, users can simply ask questions such as:

- What are the major findings of this report?
- Summarize the important points from all uploaded documents.
- Compare the information presented in two different documents.
- What are the differences between the two reports?
- Find specific dates, figures, names, and statistics.
- Explain a particular concept using the uploaded documents.
- Generate a structured analysis based on multiple sources.

The system retrieves relevant information from the uploaded documents and uses an LLM to generate answers grounded in the retrieved context.

Unlike a basic document chatbot, this project uses a sequential four-stage multi-agent workflow to improve retrieval, context preparation, answer generation, and response validation.

**The primary goal is to build an intelligent, modular, extensible, and user-friendly document question-answering system.**

---

# 2. Problem Statement

Working with large collections of documents creates several challenges.

### 2.1 Manual Information Retrieval

Finding specific information in lengthy documents requires considerable time and effort.

### 2.2 Multiple Document Analysis

Users often need to compare information across several documents. Traditional document readers do not provide intelligent cross-document reasoning.

### 2.3 Context Limitations

Sending complete documents directly to an LLM is inefficient and may exceed the model's context window.

### 2.4 Hallucination

LLMs may generate incorrect information when they do not have sufficient context or when they rely entirely on their pretrained knowledge.

### 2.5 Inconsistent Responses

A basic RAG pipeline may retrieve irrelevant chunks, produce poorly structured context, or generate answers that are not sufficiently supported by the documents.

### 2.6 Document Accessibility

Users may have information distributed across PDF reports and Word documents. A useful document intelligence system should support both formats.

### Our Solution

This project addresses these challenges through a combination of document processing, vector-based semantic retrieval, multi-agent coordination, context optimization, and response validation.

---

# 3. Project Objectives

The major objectives are:

1. Build an intelligent document-based question-answering system.
2. Implement a Retrieval-Augmented Generation architecture.
3. Develop a sequential four-agent processing pipeline.
4. Support PDF and DOCX document formats.
5. Allow users to upload multiple documents in one session.
6. Retrieve relevant information using semantic similarity.
7. Improve answer quality through context optimization.
8. Reduce unsupported answers through validation.
9. Support multiple LLM providers and models.
10. Provide real-time streaming responses.
11. Maintain conversational history.
12. Enable cross-document analysis.
13. Provide reusable custom slash commands.
14. Implement account authentication and cloud-backed custom commands.
15. Export conversations into PDF and Word documents.
16. Provide a clean, accessible, projector-friendly interface.

---

# 4. Key Features

## 4.1 Intelligent RAG-Based Question Answering

Ask natural-language questions about uploaded documents.

The system retrieves relevant document chunks and supplies them to an LLM for context-aware answer generation.

## 4.2 Four-Stage Multi-Agent Pipeline

A sequential architecture consisting of:

- Retriever Agent
- Context Optimizer Agent
- Answer Generator Agent
- Validator Agent

Each stage performs a specialized task.

## 4.3 Multi-Document Upload

Upload multiple documents together and retrieve information across the uploaded collection.

## 4.4 PDF and Word Support

Supported document formats:

- PDF (`.pdf`)
- Microsoft Word (`.docx`)

The document-processing layer handles text extraction and preparation for retrieval.

## 4.5 Semantic Search

Uses embeddings and vector similarity to identify relevant document chunks instead of relying only on exact keyword matching.

## 4.6 Multiple LLM Providers

The application supports configurable model providers, including:

- OpenRouter
- Groq
- Google Gemini
- Hugging Face
- OpenAI (optional)

Model availability and access depend on provider configuration and API credentials.

## 4.7 Real-Time Streaming

Uses Server-Sent Events (SSE) to stream responses progressively to the frontend.

## 4.8 Conversation History

Maintains local browser-based chat history using IndexedDB.

## 4.9 Custom Slash Commands

Create, edit, manage, and reuse predefined AI instructions through slash commands.

## 4.10 User Authentication

Supabase Auth integration provides an account-based authentication foundation.

## 4.11 PDF and DOCX Export

Export conversations into downloadable PDF or Word documents.

## 4.12 Response Comparison

Compare responses generated through supported models or configurations.

## 4.13 Visual Representations

Display generated visual representations and structured information where supported by the pipeline.

## 4.14 API Monitoring

Provides application status and API-related monitoring information.

## 4.15 Projector-Friendly Interface

The frontend uses a high-contrast light theme with:

- White backgrounds
- Dark text
- Larger typography
- Clear borders
- Improved spacing
- Readable chat messages
- Accessible controls

---

# 5. System Architecture

The project follows a modular full-stack architecture.

### High-Level Architecture

```mermaid
flowchart TD
    A[User] --> B[React Frontend]
    B --> C[FastAPI Backend]

    C --> D[Document Upload]
    D --> E[PDF / DOCX Processing]
    E --> F[Text Extraction]
    F --> G[Text Chunking]
    G --> H[Embedding Generation]
    H --> I[FAISS Vector Store]

    J[User Question] --> K[Retriever Agent]
    I --> K

    K --> L[Context Optimizer Agent]
    L --> M[Answer Generator Agent]
    M --> N[LLM Provider]
    N --> O[Validator Agent]
    O --> P[Final Answer]

    P --> Q[SSE Streaming]
    Q --> B

    R[Supabase Auth] --> B
    S[Supabase PostgreSQL] --> T[Custom Commands]
    T --> B

    B --> U[IndexedDB Chat History]
    B --> V[PDF / DOCX Export]
```

### Architecture Components

| Component           | Responsibility                            |
| ------------------- | ----------------------------------------- |
| React Frontend      | User interaction and presentation         |
| FastAPI Backend     | API handling and orchestration            |
| Document Processor  | PDF and DOCX processing                   |
| Embedding Model     | Converts text into vector representations |
| FAISS               | Vector similarity search                  |
| Retriever Agent     | Retrieves relevant document chunks        |
| Context Optimizer   | Refines retrieved context                 |
| Answer Generator    | Generates context-aware answers           |
| Validator Agent     | Checks generated responses                |
| LLM Providers       | Language generation                       |
| Supabase Auth       | User authentication                       |
| Supabase PostgreSQL | Custom command persistence                |
| IndexedDB           | Local conversation storage                |
| Export Engine       | PDF and DOCX generation                   |

---

# 6. Multi-Agent Architecture

One of the most important aspects of this project is its four-stage sequential agent pipeline.

Instead of asking one LLM to perform every operation, the system separates the workflow into specialized stages.

## Agent 1: Retriever Agent

**Primary responsibility:** Retrieve relevant information from the uploaded documents.

### Workflow

1. Receives the user's question.
2. Processes the query.
3. Searches the vector database.
4. Identifies semantically relevant document chunks.
5. Collects relevant context and source information.
6. Passes retrieved information to the next agent.

### Why is it important?

The quality of a RAG response depends heavily on the quality of retrieved information.

If irrelevant information is retrieved, the generated answer may also become inaccurate.

The Retriever Agent focuses on finding useful document context before answer generation.

## Agent 2: Context Optimizer Agent

**Primary responsibility:** Improve the quality and relevance of retrieved context.

### Workflow

1. Receives retrieved document chunks.
2. Examines the relevance of the retrieved information.
3. Organizes useful context.
4. Removes unnecessary information where supported.
5. Prepares a more focused context for answer generation.

### Why is it important?

Retrieval may return multiple chunks containing overlapping or partially relevant information.

The Context Optimizer helps prepare a more useful context for the generation stage.

## Agent 3: Answer Generator Agent

**Primary responsibility:** Generate the final response using retrieved context.

### Workflow

1. Receives the user question.
2. Receives optimized document context.
3. Constructs the generation input.
4. Sends the request to the configured LLM provider.
5. Generates a natural-language answer.

### Expected behaviour

- Answer using relevant document information.
- Maintain the context of the question.
- Present information in a readable format.
- Avoid unsupported claims.
- Indicate when sufficient information is unavailable.

## Agent 4: Validator Agent

**Primary responsibility:** Validate the generated response before returning it.

### Workflow

1. Receives the generated answer.
2. Examines the answer against the available context.
3. Identifies unsupported or potentially inaccurate claims.
4. Applies the configured validation logic.
5. Returns the validated response or an appropriate correction.

### Why is it important?

A generated answer should not automatically be considered correct simply because an LLM produced it.

The Validator Agent adds a separate verification stage to the workflow.

**Important:** Validation reduces the risk of unsupported answers but does not guarantee complete factual accuracy.

---

# 7. RAG Pipeline – End-to-End Workflow

The application follows a document ingestion and question-answering workflow.

## Phase 1: Document Ingestion

```mermaid
flowchart TD
    A[Upload Documents] --> B{Document Type}
    B -->|PDF| C[PDF Processor]
    B -->|DOCX| D[DOCX Processor]
    C --> E[Extract Text]
    D --> E
    E --> F[Text Cleaning]
    F --> G[Text Chunking]
    G --> H[Generate Embeddings]
    H --> I[Store Vectors in FAISS]
    I --> J[Documents Ready]
```

### Step 1: Document Upload

The user uploads one or more supported documents.

### Step 2: Document Processing

The backend identifies the supported document format and uses the appropriate document-processing component.

### Step 3: Text Extraction

Text is extracted from the uploaded documents.

### Step 4: Text Cleaning

The extracted content is prepared for downstream processing.

### Step 5: Text Chunking

Large documents are divided into smaller text segments.

The chunking configuration uses:

- `CHUNK_SIZE`
- `CHUNK_OVERLAP`

Chunk size determines the approximate amount of text contained in a chunk.

Chunk overlap preserves contextual continuity between neighbouring chunks.

### Step 6: Embedding Generation

The text chunks are converted into vector representations using an embedding model.

### Step 7: Vector Storage

The generated vectors are stored in FAISS for similarity-based retrieval.

---

## Phase 2: Question Answering

```mermaid
flowchart TD
    A[User Question] --> B[Query Processing]
    B --> C[Retriever Agent]
    C --> D[FAISS Similarity Search]
    D --> E[Relevant Chunks]
    E --> F[Context Optimizer]
    F --> G[Answer Generator]
    G --> H[Configured LLM]
    H --> I[Validator Agent]
    I --> J[Final Response]
    J --> K[SSE Streaming]
    K --> L[Frontend]
```

The user submits a question.

The system retrieves relevant document chunks, optimizes the context, generates an answer using the selected LLM, validates the response, and streams the result to the frontend.

---

# 8. Supported Document Formats

The application supports the following document types:

| Format         | Extension | Support         |
| -------------- | --------- | --------------- |
| PDF            | `.pdf`    | Supported       |
| Microsoft Word | `.docx`   | Supported       |
| DOC            | `.doc`    | Not established |
| TXT            | `.txt`    | Not established |
| Excel          | `.xlsx`   | Not established |

### PDF Processing

PDF documents are processed through the PDF processing layer.

The system extracts available textual content and prepares it for chunking and embedding generation.

### Word Document Processing

DOCX documents are handled through the document-processing layer.

The extracted text follows the same downstream RAG ingestion workflow.

### Multi-Document Processing

Users can upload multiple supported documents within a session.

The application processes the supported documents and makes their extracted content available for retrieval.

This enables questions that require information from multiple uploaded sources.

---

# 9. Multi-Document Intelligence

Multi-document retrieval is an important capability of the application.

Instead of restricting the user to one document, the system allows information to be retrieved from a collection of uploaded documents.

### Example

Suppose a user uploads:

1. Annual Financial Report.pdf
2. Employee Salary Report.docx
3. Company Performance Report.pdf

The user can ask:

- Compare employee salary growth with company performance.
- Identify the financial trends across the reports.
- Summarize the common findings.
- Find information that appears in multiple documents.
- Compare the figures mentioned in different documents.

### Benefits

- Cross-document information retrieval.
- Reduced manual searching.
- More efficient document analysis.
- Better access to information distributed across files.

The reliability of cross-document answers depends on document extraction quality, retrieval relevance, and the available context.

---

# 10. Intelligent Retrieval System

The retrieval layer is responsible for finding useful document information.

### Embedding-Based Retrieval

An embedding model converts text into numerical vectors.

These vectors represent semantic information and allow the system to identify related text even when the wording is different.

For example:

Question:

"What is the company's yearly revenue?"

Relevant document text:

"The organization generated annual income of ₹50 crore."

A semantic retrieval system can identify the relationship between these expressions.

### FAISS Vector Database

FAISS is used for vector similarity search.

Its primary responsibilities include:

- Vector indexing.
- Similarity-based retrieval.
- Efficient searching through document embeddings.
- Supporting the document retrieval stage.

### Chunking Strategy

The project uses configurable chunk size and overlap.

A suitable chunking strategy helps preserve context while keeping retrieval units manageable.

### Retrieval Quality

Retrieval quality depends on:

- Document extraction.
- Chunk size.
- Chunk overlap.
- Embedding model.
- Similarity search configuration.
- Query formulation.
- Available document context.

---

# 11. LLM Provider Integration

The application supports multiple configurable language model providers.

This provides flexibility when selecting an LLM based on availability, performance, cost, and application requirements.

### Supported Providers

| Provider      | Purpose                                    |
| ------------- | ------------------------------------------ |
| OpenRouter    | Access to supported hosted language models |
| Groq          | Fast LLM inference                         |
| Google Gemini | Gemini model integration                   |
| Hugging Face  | Supported hosted model integration         |
| OpenAI        | Optional OpenAI integration                |

### Default Model

The previously configured OpenRouter default is:

`openai/gpt-oss-20b:free`

Actual model availability depends on the provider.

### Provider Configuration

The user can configure the relevant provider credentials through backend environment variables.

The application should never expose private provider API keys in frontend source code.

### Embedding Models

Sentence Transformers is used as an embedding-related component, with a configured fallback mechanism.

**Note:** Embedding models and generation models perform different tasks.

- Embedding models convert text into vectors.
- Generation models generate natural-language responses.

---

# 12. Chat Interface and Conversation Management

The frontend provides a conversational interface for interacting with uploaded documents.

### Major capabilities

- Natural-language question input.
- Streaming AI responses.
- Document-based question answering.
- Conversation history.
- Message formatting.
- Source and citation presentation where available.
- Comparison mode.
- Pipeline information.
- Generated visual representations.
- Upload controls.
- Model and provider selection.

### IndexedDB Chat History

Chat history is currently maintained locally through IndexedDB.

This means:

- Conversations persist across normal browser restarts.
- Data remains associated with the browser profile.
- Clearing site data may delete conversations.
- Conversations do not automatically synchronize across devices.

### Local Preferences

The frontend uses browser storage for local preferences and session-related information.

### Important Storage Distinction

Local browser history and cloud-backed user data are separate storage mechanisms.

The current Supabase integration should not be interpreted as automatic cloud synchronization of all historical conversations.

---

# 13. Custom Slash Commands

The application includes a reusable custom slash-command system.

Slash commands allow users to execute predefined instructions without repeatedly typing long prompts.

### Example Commands

| Slash Command | Example Purpose               |
| ------------- | ----------------------------- |
| `/summarize`  | Summarize document content    |
| `/explain`    | Explain a concept             |
| `/compare`    | Compare retrieved information |
| `/analyze`    | Perform structured analysis   |
| `/extract`    | Extract relevant information  |

The actual available commands depend on the configured command definitions.

### Main Capabilities

- Create new commands.
- Edit existing commands.
- Remove commands.
- Reuse saved commands.
- Display command suggestions.
- Autocomplete slash commands.
- Preview command instructions.
- Import and export command definitions.
- Support command variables where configured.

### Why Slash Commands?

Consider a user who frequently needs detailed summaries.

Instead of typing the same instruction every time, the user can define a reusable command and execute it whenever required.

This improves productivity and provides consistent prompt structures.

### Command Architecture

The backend contains a dedicated command module.

The frontend contains dedicated command components, command parsing, autocomplete, and command-management functionality.

---

# 14. Authentication and Supabase Integration

The project includes a Supabase integration foundation.

Supabase provides managed authentication and PostgreSQL-based cloud persistence.

### Supabase Auth

Authentication provides the foundation for user accounts and account-based functionality.

Expected user-facing capabilities include:

- Account creation.
- Sign-in.
- Authenticated sessions.
- User-specific functionality.

Actual account availability depends on successful Supabase project configuration and authentication verification.

### Supabase PostgreSQL

PostgreSQL is used for cloud-backed custom-command persistence.

The project includes a migration:

`supabase/migrations/001_create_custom_commands.sql`

### Environment Variables

The backend configuration includes:

- `SUPABASE_URL`
- `SUPABASE_ANON_KEY`
- `SUPABASE_SERVICE_ROLE_KEY` (optional)

### Important Security Rule

The service-role key is highly privileged.

It must remain on the backend and must never be exposed through frontend environment variables or committed to GitHub.

### Storage Architecture

| Data                  | Storage                                               |
| --------------------- | ----------------------------------------------------- |
| Chat history          | Browser IndexedDB                                     |
| Theme/preferences     | Browser localStorage                                  |
| Document embeddings   | FAISS                                                 |
| Custom slash commands | Supabase PostgreSQL                                   |
| User authentication   | Supabase Auth                                         |
| Uploaded files        | Depends on configured document-storage implementation |

### Important Note

Existing IndexedDB conversations are not automatically migrated to Supabase.

Cloud synchronization of chat history requires a separate implementation.

---

# 15. Chat Export – PDF and DOCX

The application includes a conversation-export feature.

Users can export conversations into two document formats.

### Supported Export Formats

1. PDF
2. Microsoft Word (`.docx`)

### Export Capabilities

The export functionality is designed to preserve:

- User questions.
- Assistant answers.
- Conversation structure.
- Readable formatting.
- Supported Markdown formatting.
- Available images where resolvable.

### Export Workflow

```mermaid
flowchart TD
    A[Open Chat Export] --> B[Select Conversations]
    B --> C[Choose Export Format]
    C --> D{Format}
    D -->|PDF| E[PDF Exporter]
    D -->|DOCX| F[DOCX Exporter]
    E --> G[Resolve Images]
    F --> G
    G --> H[Format Content]
    H --> I[Generate Document]
    I --> J[Download]
```

### Why Both Formats?

PDF is useful for sharing and preserving a fixed document layout.

DOCX is useful when users want to edit the exported conversation in Microsoft Word.

### Export Architecture

The backend contains dedicated export modules for:

- PDF generation.
- DOCX generation.
- Markdown parsing.
- Image resolution.
- Export schemas.

---

# 16. Visual Representation and Data Visualization

The application also includes a visual-representation component.

Where supported by the response-generation pipeline, the application can present generated visual information alongside textual answers.

This makes complex information easier to understand.

### Possible Use Cases

- Understanding numerical information.
- Reviewing trends.
- Interpreting structured information.
- Presenting generated visual content.

Generated image assets are managed through the project's generated-image storage mechanism.

The availability of a particular visualization depends on the question, model output, and supported rendering workflow.

---

# 17. Technology Stack

## Frontend

| Technology         | Purpose                           |
| ------------------ | --------------------------------- |
| React              | Component-based UI                |
| TypeScript         | Type safety                       |
| Vite               | Development server and build tool |
| Tailwind CSS       | Styling                           |
| CSS                | Custom design system              |
| IndexedDB          | Local chat persistence            |
| localStorage       | Local preferences                 |
| Server-Sent Events | Streaming responses               |

## Backend

| Technology                | Purpose                                       |
| ------------------------- | --------------------------------------------- |
| Python                    | Backend programming                           |
| FastAPI                   | REST API framework                            |
| Uvicorn                   | ASGI server                                   |
| FAISS                     | Vector similarity search                      |
| Sentence Transformers     | Embeddings                                    |
| PDF processing libraries  | PDF text extraction                           |
| DOCX processing libraries | Word document extraction                      |
| Supabase                  | Authentication and cloud database integration |
| Pydantic                  | Data validation                               |

## AI and Machine Learning

| Technology           | Purpose                              |
| -------------------- | ------------------------------------ |
| RAG                  | Grounded document question answering |
| LLMs                 | Natural-language generation          |
| Embeddings           | Semantic representation              |
| Vector Search        | Relevant context retrieval           |
| Multi-Agent Pipeline | Sequential task orchestration        |

## Cloud and Development

| Technology       | Purpose                             |
| ---------------- | ----------------------------------- |
| Git              | Version control                     |
| GitHub           | Source code hosting                 |
| Supabase         | Cloud authentication and PostgreSQL |
| Vercel           | Frontend deployment option          |
| Docker / Coolify | Backend deployment option           |

---

# 18. Project Directory Structure

The following structure represents the major modules of the project. Some supporting files and configuration files are omitted for readability.

```text
RAG-PDF-Chat-Multi-Agent-Pipeline/
│
├── backend/
│   │
│   ├── app/
│   │   ├── agents/
│   │   │   ├── assembler.py
│   │   │   ├── extractor.py
│   │   │   ├── optimizer.py
│   │   │   ├── pipeline.py
│   │   │   └── synthesizer.py
│   │   │
│   │   ├── commands/
│   │   │   ├── defaults.py
│   │   │   ├── schemas.py
│   │   │   ├── service.py
│   │   │   ├── store.py
│   │   │   └── supabase_client.py
│   │   │
│   │   ├── export/
│   │   │   ├── docx_exporter.py
│   │   │   ├── image_resolver.py
│   │   │   ├── markdown_parser.py
│   │   │   ├── pdf_exporter.py
│   │   │   └── schemas.py
│   │   │
│   │   ├── intelligent_rag/
│   │   │   ├── answer_generator.py
│   │   │   ├── document_profile.py
│   │   │   ├── orchestrator.py
│   │   │   ├── retriever.py
│   │   │   └── schemas.py
│   │   │
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   └── schemas.py
│   │   │
│   │   ├── routes/
│   │   │   ├── auth.py
│   │   │   ├── chat.py
│   │   │   ├── commands.py
│   │   │   ├── export.py
│   │   │   └── upload.py
│   │   │
│   │   ├── services/
│   │   │   ├── document_processor.py
│   │   │   ├── ip_rate_limit.py
│   │   │   ├── llm_service.py
│   │   │   ├── pdf_processor.py
│   │   │   └── vector_store.py
│   │   │
│   │   ├── main.py
│   │   └── config.py
│   │
│   ├── tests/
│   │
│   ├── generated_images/
│   ├── requirements.txt
│   └── .env.example
│
├── frontend/
│   │
│   ├── src/
│   │   ├── components/
│   │   │   ├── chat/
│   │   │   ├── commands/
│   │   │   ├── layout/
│   │   │   ├── sections/
│   │   │   └── ui/
│   │   │
│   │   ├── hooks/
│   │   ├── lib/
│   │   ├── pages/
│   │   ├── styles/
│   │   ├── types/
│   │   ├── App.tsx
│   │   └── main.tsx
│   │
│   ├── tests/
│   ├── index.html
│   ├── package.json
│   └── vite.config.ts
│
├── supabase/
│   └── migrations/
│       └── 001_create_custom_commands.sql
│
├── README.md
└── .gitignore
```

---

# 19. Backend Architecture

The backend is developed using Python and FastAPI.

It is organized into independent modules to improve maintainability and separation of responsibilities.

### 19.1 Agents

Contains the components responsible for the multi-agent processing workflow.

### 19.2 Intelligent RAG

Contains retrieval, orchestration, document profiling, and answer-generation components.

### 19.3 Commands

Handles custom slash-command definitions, schemas, persistence, and Supabase integration.

### 19.4 Export

Contains document-export functionality.

Responsibilities include:

- PDF generation.
- DOCX generation.
- Markdown formatting.
- Image resolution.

### 19.5 Routes

Contains API route modules for application functionality.

### 19.6 Services

Contains reusable application services such as:

- LLM communication.
- Document processing.
- PDF processing.
- Vector storage.
- Request rate limiting.

### 19.7 Models

Contains data schemas and application models.

---

# 20. Frontend Architecture

The frontend uses React and TypeScript with Vite.

The application follows a component-based architecture.

### Components

Reusable interface elements are organized into:

- Chat components.
- Command-management components.
- Layout components.
- Landing-page sections.
- Shared UI components.

### Hooks

Custom React hooks manage application behaviour and reusable state logic.

### Libraries

Contains reusable utilities for:

- API communication.
- Chat state.
- Authentication sessions.
- Command parsing.
- Guest command handling.
- Streaming response parsing.

### Pages

Contains application-level pages such as:

- Home page.
- Chat interface.
- About page.
- API status page.

### Styling

The frontend uses Tailwind CSS and custom CSS.

The current interface follows a projector-friendly light design system with high-contrast typography.

---

# 21. Database and Storage Architecture

The project uses a combination of local storage, vector storage, and cloud-backed services.

### IndexedDB

Used for local chat-history persistence.

### localStorage

Used for browser preferences and session-related local information.

### FAISS

Used for document embedding storage and vector similarity retrieval.

### Supabase PostgreSQL

Used for cloud-backed custom-command persistence.

### Supabase Auth

Provides the authentication foundation.

### Important Architectural Distinction

Not all project data is stored in one database.

Each storage component serves a different purpose.

The current architecture should not be described as a fully cloud-synchronized application because chat history remains local unless a separate cloud-sync implementation is added.

---

# 22. API Documentation

The backend exposes HTTP API endpoints through FastAPI.

The application includes the following previously established API paths:

| Endpoint           | Purpose                         |
| ------------------ | ------------------------------- |
| `/`                | Root/application information    |
| `/health`          | Health check                    |
| `/models`          | Model information               |
| `/pipeline-info`   | Pipeline information            |
| `/status`          | Application status              |
| `/runtime-summary` | Runtime information             |
| `/upload`          | Document upload                 |
| `/ask`             | Question answering              |
| `/ask/stream`      | Streaming question answering    |
| `/api/oversight`   | Oversight-related functionality |

Additional route modules are present for authentication, commands, and exports.

Their exact HTTP paths and request schemas should be checked in the current FastAPI route definitions before publishing endpoint-level integration examples.

### Interactive API Documentation

When the backend is running, FastAPI's interactive documentation can be accessed at:

`http://localhost:8000/docs`

Alternative documentation:

`http://localhost:8000/redoc`

---

# 23. Environment Variables

The backend uses environment variables for application configuration and provider credentials.

Create a local environment file:

`backend/.env`

Start by copying the example file:

```powershell
Copy-Item backend/.env.example backend/.env
```

### Supabase Variables

| Variable                    | Description                     |
| --------------------------- | ------------------------------- |
| `SUPABASE_URL`              | Supabase project URL            |
| `SUPABASE_ANON_KEY`         | Supabase public/anon key        |
| `SUPABASE_SERVICE_ROLE_KEY` | Optional privileged backend key |

### LLM Provider Variables

Configure the API credentials required by the providers you intend to use.

The exact variable names should be taken from `backend/.env.example` and the backend configuration.

### Security Guidelines

- Never commit `backend/.env`.
- Never expose private API keys in frontend source code.
- Never publish a Supabase service-role key.
- Use placeholder values in `.env.example`.
- Keep production credentials in deployment secrets.
- Rotate credentials immediately if accidentally exposed.

---

# 24. Installation and Setup

Follow these steps to run the project locally.

## Prerequisites

Install the following:

| Software    | Requirement                       |
| ----------- | --------------------------------- |
| Python      | 3.11 or newer                     |
| Node.js     | 18 or newer                       |
| npm         | Compatible with installed Node.js |
| Git         | Latest stable version             |
| Code Editor | VS Code recommended               |

You also need API credentials for whichever external LLM providers you want to use.

## Step 1: Clone the Repository

```bash
git clone https://github.com/AgaChintu/RAG-PDF-Chat-Multi-Agent-Pipeline.git
```

Navigate to the project:

```bash
cd RAG-PDF-Chat-Multi-Agent-Pipeline
```

## Step 2: Backend Setup

Navigate to the backend:

```bash
cd backend
```

Create a virtual environment:

```bash
python -m venv venv
```

Activate it on Windows PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

On Linux/macOS:

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Step 3: Configure Environment Variables

Create the backend environment file from the example.

From the project root:

```powershell
Copy-Item backend/.env.example backend/.env
```

Open `backend/.env` and configure the required values.

Do not upload this file to GitHub.

## Step 4: Start the Backend

Navigate to the backend directory if you are not already there:

```bash
cd backend
```

Start FastAPI:

```bash
uvicorn app.main:app --reload --port 8000
```

The backend should be available at:

`http://localhost:8000`

API documentation:

`http://localhost:8000/docs`

## Step 5: Frontend Setup

Open a second terminal.

Navigate to the frontend:

```bash
cd frontend
```

Install dependencies:

```bash
npm install
```

Start the development server:

```bash
npm run dev
```

Vite will display the local development URL in the terminal.

Open that URL in your browser.

---

# 25. Supabase Configuration

Supabase is used for authentication and cloud-backed custom-command functionality.

## Step 1: Create a Supabase Project

Visit:

[https://supabase.com/](https://supabase.com/)

Create a new project.

## Step 2: Obtain API Credentials

Open:

Supabase Dashboard → Project Settings → API

Copy:

- Project URL.
- Anon/public key.
- Service-role key only if the backend configuration requires it.

## Step 3: Update Backend Environment Variables

Configure:

```env
SUPABASE_URL=your_supabase_project_url
SUPABASE_ANON_KEY=your_supabase_anon_key
SUPABASE_SERVICE_ROLE_KEY=your_service_role_key
```

Do not put real credentials in GitHub.

## Step 4: Run the SQL Migration

Open the Supabase SQL Editor.

Locate:

`supabase/migrations/001_create_custom_commands.sql`

Copy the migration SQL and execute it in the intended Supabase project.

## Step 5: Restart Backend

Restart FastAPI after changing environment variables.

## Step 6: Verify Integration

Test authentication and custom-command functionality using the configured application.

Ensure the appropriate database permissions and Row Level Security policies are configured before production use.

---

# 26. Running the Application

The project uses two development servers.

### Terminal 1 – Backend

```bash
cd backend
```

Activate the virtual environment and run:

```bash
uvicorn app.main:app --reload --port 8000
```

### Terminal 2 – Frontend

```bash
cd frontend
npm run dev
```

### Application Access

| Service           | Address                                |
| ----------------- | -------------------------------------- |
| Frontend          | Vite development URL shown in terminal |
| Backend           | `http://localhost:8000`                |
| API Documentation | `http://localhost:8000/docs`           |
| ReDoc             | `http://localhost:8000/redoc`          |

Make sure the frontend API configuration points to the correct backend URL.

---

# 27. Testing and Quality Assurance

The project includes automated tests and frontend verification workflows.

### Backend Tests

Run the backend test suite from the backend directory:

```bash
python -m unittest discover -s tests -v
```

### Frontend Type Checking

```bash
npm run typecheck
```

### Frontend Linting

```bash
npm run lint
```

### Production Build

```bash
npm run build
```

### Frontend Node Tests

The project includes tests for command parsing and SSE resilience.

For example:

```bash
node --test --experimental-strip-types tests/command-parser.test.ts
```

Use the test commands and scripts defined in the current `frontend/package.json`.

### Test Coverage Areas

The project includes tests for:

- Custom-command Supabase integration logic.
- Chat export.
- Multi-document and DOCX processing.
- Command parsing.
- SSE resilience.

### Previously Reported Verification

The development checkpoint reported:

- Backend: 73/73 tests passed.
- Frontend: Type checking passed.
- Frontend: Linting passed with zero warnings.
- Frontend: Production build passed.
- Frontend Node tests: 12/12 passed in the reported run.

**Testing qualification:** Supabase integration tests used mocked services. A successful mocked test does not independently establish that a real Supabase project, authentication flow, database permissions, or RLS configuration is working.

---

# 28. Security Considerations

Security is important because the application handles user documents, external API credentials, and potentially private information.

### API Key Protection

All private LLM credentials should remain on the backend.

### Supabase Security

Use appropriate authentication, database permissions, and Row Level Security policies.

Do not expose the service-role key to browser clients.

### Document Privacy

Uploaded documents should be treated as potentially sensitive user data.

The application should use appropriate access controls and avoid exposing one user's document data to another user.

### Session Isolation

Ensure document retrieval and vector-store access are scoped to the intended user or session.

### Input Validation

Validate uploaded file types, file sizes, request parameters, and user input.

### Production Deployment

Use HTTPS, secure secret management, appropriate CORS configuration, and production-ready error handling.

---

# 29. Performance and Optimization

Several architectural choices support application performance.

### 29.1 Chunk-Based Processing

Large documents are divided into smaller units instead of sending complete documents to an LLM.

### 29.2 Vector Retrieval

Semantic search retrieves relevant information rather than repeatedly processing every document.

### 29.3 Context Optimization

The context optimizer prepares focused information for the answer-generation stage.

### 29.4 SSE Streaming

Streaming allows users to receive responses progressively.

### 29.5 Modular Architecture

Independent services make the application easier to maintain and extend.

### 29.6 Configurable Models

Multiple provider options offer flexibility when choosing inference services.

---

# 30. Current Limitations

The project is actively evolving. Some architectural capabilities have important limitations.

1. **Local Chat Persistence:** Chat history is currently stored in IndexedDB and does not automatically synchronize between devices.
2. **Supabase Verification:** Real cloud authentication and database behaviour must be tested against the configured Supabase project.
3. **Document Extraction:** PDF and DOCX extraction quality depends on the source document. Scanned PDFs may require OCR support.
4. **Vector Store:** FAISS is used for vector retrieval; production multi-user deployments require carefully managed session isolation and persistence.
5. **LLM Availability:** External model availability depends on provider access, quotas, credentials, and service health.
6. **Hallucination:** Multi-agent validation can reduce unsupported answers but cannot guarantee that every generated statement is correct.
7. **Cross-Device Chat Sync:** A separate cloud chat-history synchronization implementation is required.
8. **Document Storage:** Persistent cloud storage of uploaded documents depends on the configured storage implementation.

---

# 31. Future Enhancements

Potential future improvements include:

### AI and RAG

- Advanced hybrid retrieval.
- Reranking models.
- Better query rewriting.
- Improved document understanding.
- OCR for scanned PDFs.
- Table and image extraction.
- More advanced citation verification.
- Improved hallucination evaluation.
- Retrieval-quality benchmarking.

### Multi-Agent System

- More specialized agents.
- Improved agent coordination.
- Parallel retrieval.
- Advanced validation.
- Agent-level performance monitoring.

### User and Cloud Features

- Cloud-based chat history.
- Cross-device synchronization.
- User-specific document collections.
- Cloud document storage.
- Conversation backup and restoration.
- Role-based access control.

### Document Intelligence

- Excel document support.
- PowerPoint support.
- Better table extraction.
- Document comparison.
- Advanced report generation.

### Product Improvements

- Team collaboration.
- Document sharing.
- Advanced analytics dashboard.
- Improved export customization.
- More configurable slash commands.

---

# 32. Troubleshooting

## Problem 1: Backend Does Not Start

Check whether the virtual environment is activated.

Install dependencies:

```bash
pip install -r requirements.txt
```

Check that the required environment variables are configured.

## Problem 2: Frontend Cannot Connect to Backend

Verify:

- Backend is running.
- API base URL is correct.
- CORS configuration allows the frontend origin.
- Required API routes are available.

## Problem 3: LLM Request Fails

Check:

- API key validity.
- Provider configuration.
- Model availability.
- API quota.
- Provider service status.
- Request format.

## Problem 4: Document Upload Fails

Check:

- Supported file extension.
- File size.
- Backend logs.
- Document processing dependencies.
- File validation rules.

## Problem 5: No Relevant Context Is Retrieved

Check:

- Document ingestion completed.
- Text extraction succeeded.
- Embeddings were generated.
- FAISS index contains the expected vectors.
- Session/document association is correct.

## Problem 6: Supabase Integration Fails

Check:

- Project URL.
- Anon key.
- Service-role configuration, if used.
- Database migration.
- Database permissions.
- Row Level Security policies.
- Backend logs.

## Problem 7: Chat History Is Missing

Check whether the same browser profile is being used.

Clearing browser site data can remove IndexedDB records.

Remember that local chat history does not automatically synchronize between devices.

---

# 33. Contributing

Contributions, suggestions, and improvements are welcome.

### Contribution Workflow

1. Fork the repository.
2. Create a new branch.
3. Implement your changes.
4. Run relevant tests.
5. Commit your changes.
6. Push your branch.
7. Open a Pull Request.

Example:

```bash
git checkout -b feature/new-feature
```

After making changes:

```bash
git add .
git commit -m "feat: add new feature"
git push origin feature/new-feature
```

Please maintain the existing modular architecture and avoid committing credentials, environment files, or private user data.

---

# 34. License

A license should be added to the repository before specifying redistribution permissions.

Until a license is included, do not assume that the project is open for unrestricted reuse or redistribution.

---

# 35. Acknowledgements

This project brings together multiple open-source technologies, AI frameworks, language models, and developer tools.

Special acknowledgement to the developers and communities behind:

- Python
- FastAPI
- React
- TypeScript
- Vite
- Tailwind CSS
- FAISS
- Sentence Transformers
- Supabase
- Hugging Face
- OpenRouter
- Groq
- Google Gemini
- OpenAI

---

# Final Note

RAG-PDF-Chat-Multi-Agent-Pipeline is an evolving full-stack AI project focused on making document intelligence more accessible through Retrieval-Augmented Generation, semantic search, multi-agent orchestration, and conversational AI.

The project demonstrates how document processing, vector databases, language models, and specialized AI agents can work together to build a practical document question-answering application.

**Built with Python, React, FastAPI, RAG, Multi-Agent AI, FAISS, and modern LLM technologies.**

---

\<p align="center">
&#x20; \<strong>RAG-PDF-Chat-Multi-Agent-Pipeline\</strong>
&#x20; \<br/>
&#x20; \<em>Transforming Documents into Interactive Knowledge.\</em>
\</p>
