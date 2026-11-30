# wordtally

Count words and lines in text files, and see which words come up most.

## Install

```
pip install wordtally-cli
```

## First run

```
$ wordtally sample.txt
sample.txt: 6 words, 2 lines
```

Add `--top 3` to list the three most common words. Words are counted after the
active profile's stopwords are removed, so short filler words do not crowd the list.

## License

MIT
