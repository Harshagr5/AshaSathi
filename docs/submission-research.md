# Research and sources

## National context

A PIB backgrounder published on 20 September 2026 reports over **10.40 lakh ASHAs**
as of 31 December 2025. A Ministry of Rural Development release from 6 February
2025 reports **6.65 lakh villages in India**. The village figure describes the
national landscape; it is not an ASHA coverage count.

- [PIB: Health and Nutrition in Every Home](https://www.pib.gov.in/PressNoteDetails.aspx?ModuleId=3&NoteId=160043&lang=1&reg=3)
- [Ministry of Rural Development / PIB](https://www.pib.gov.in/Pressreleaseshare.aspx?PRID=2100410&lang=2&reg=48)
- [NHM ASHA guidelines](https://nhm.gov.in/images/pdf/communitisation/task-group-reports/guidelines-on-asha.pdf)

The rural staffing norm of one ASHA per 1,000 population is a planning guideline,
with exceptions for dispersed and difficult areas. It is not a measured count of
unique people or families served. No national beneficiary total is inferred from
that norm in this project.

## Documentation and retrieval

*At the frontlines of digitisation* (BMJ Open, 2022) describes fragmented systems
and barriers to accurate, complete and timely frontline health records.

*Challenges in data documentation and retrieval in the ASHA diary from a usability
perspective* (Social Science and Medicine, 2025) studied 57 ASHAs through observation,
interviews and task analysis. It informs the focus on documentation and retrieval.

- [BMJ Open study](https://doi.org/10.1136/bmjopen-2021-051193)
- [ASHA diary study](https://www.sciencedirect.com/science/article/pii/S0277953625007014)
- [PubMed record](https://pubmed.ncbi.nlm.nih.gov/40623352/)

These sources motivate the workflow problem. Reductions in documentation time,
care delays or adverse outcomes have not been measured for this prototype.

## Technology and language scope

The application uses Gnani Prisma v3.0 for speech recognition, Gnani Timbre v3.0 for
spoken replies and a locally hosted Qwen2.5-32B-Instruct-AWQ reasoning model.

Gnani's speech documentation lists ten languages: Hindi, English, Gujarati,
Bengali, Kannada, Malayalam, Marathi, Punjabi, Tamil and Telugu. The current
application implements Hindi, English and Gujarati; the film demonstrates Hindi
and Gujarati.

- [Gnani STT](https://docs.gnani.ai/api/STT/speech-to-text)
- [Gnani TTS](https://docs.gnani.ai/api/TTS/tts-inference)
- [Gnani audio tags](https://docs.gnani.ai/api/TTS/tts-audio-tags)
- [Qwen model](https://huggingface.co/Qwen/Qwen2.5-32B-Instruct-AWQ)

## Prototype scope

Implemented workflows include separate ASHA/ANM workspaces, assigned community
records, voice/text reports, correction and confirmation, schedules, visit history,
reported concern evidence and ANM review notes.

The ordinary-phone segment is a browser simulation. Carrier integration,
production caller authentication, nationwide deployment, government-system
integration and validated regional disease-signal analytics remain future work.
The synthetic dataset demonstrates interface behavior rather than measured
adoption, concurrency or clinical performance.
