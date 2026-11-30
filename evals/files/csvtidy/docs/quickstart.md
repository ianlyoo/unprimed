# csvtidy quick start

csvtidy trims stray spaces from every cell of a CSV file.

1. Get the script: copy `csvtidy.py` into your project.
2. Tidy the sample file:

   ```
   python3 csvtidy.py -i people.csv
   ```

   You should see:

   ```
   name,city
   Ada,London
   ```

3. Write to a file instead of the screen with `--output tidy.csv`.
