# SportsMind

SportsMind is a collection of AI-powered tools for sports officials and trainers.

## Current Apps

### HoopMind

**HoopMind** is an NFHS basketball rule assistant for referees. It uses:

- Pinecone vector search for semantic rule matching
- MongoDB Atlas for structured NFHS rule storage
- A Flask-based UI for asking live game questions
- A regression test suite for rule matching

### Rule Matching Performance (Internal Tests)

On our current internal NFHS test pack:

- **Rule-level accuracy:** ~88.75%  
- **Exact rule + section + article match:** ~51%

These numbers are based on strict automated tests and will continue to improve as we refine embeddings and queries.

## Local Development

1. Clone the repo:

   ```bash
   git clone https://github.com/gridironiq/SportsMind.git
   cd SportsMind/HoopMind
