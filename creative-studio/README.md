# creative-studio — a Bob plugin

Images and videos for Bob with Google's Gemini models: edits of given images, new concepts from a brief and the
brand's design guidance, adaptations to other sizes, and image-to-video storyboards. It works from an image set
another plugin hands over, or from reference images, and never publishes anything. It needs `ffmpeg` on the
machine, and the Admin enters the Gemini API key. What every `package.yaml` field means: `contract/` in Bob's
repository.

Check it: `python -m unittest discover -s tests -t .`
