# Training a separate Riverlab strategy

The match series uses the CPU and the frozen portable model.
Training uses GPU solver examples from the clean archive. It does not use match outcomes.
The candidate replaces only the last network during evaluation. Publishing remains disabled.
None of these commands starts a poker match or contacts Slumbot.

## Google Colab

1. Open [Colab](https://colab.research.google.com/).
2. Select File, then Upload notebook.
3. Choose [Riverlab-Training-Free.ipynb](../dist/Riverlab-Training-Free.ipynb).
4. Select a free T4 GPU if available. Otherwise, select CPU.
5. Check the compute balance before running the notebook.
6. Run the cells in order.
7. Select [Riverlab-Training-Free.zip](../dist/Riverlab-Training-Free.zip) when Colab asks for the input archive.
8. Save the candidate archive before the runtime disconnects.

The notebook checks the archive digest. Keep the notebook and archive from the same build together.
The archive contains example arrays, three initial networks, Python training code and notices.
Keep the archive private. It includes model weights and solver data.
The notebook does not request access to Google Drive.
Colab can interrupt the run. The download includes only the results of this training job.

## Local GPU or CPU run

Use the project virtual environment. Choose a new output folder for every experiment.

~~~powershell
.venv/Scripts/python -m learning.series_train data/candidates/series01/input data/candidates/series01/another-run
~~~

The trainer uses eight epochs per round. Each epoch passes through the training examples once with additional difficult examples.
Each round selects the hardest 10% again. The training and validation boards do not overlap.
The trainer loads 636,416 training rows and 79,552 validation rows for this archive.

## Results

The report lists two values under before and after for each round.
The first measures estimated value loss as a fraction of the decision pot.
The second measures action frequency error against the solver.
Lower numbers indicate closer agreement for each measure.
The comparison groups related decisions by flop. The program resamples whole groups to estimate uncertainty.
These checks measure solver agreement on previously used validation boards. They cannot establish human playing strength.
The trainer never reads the final test partition or writes into the live model folder.

