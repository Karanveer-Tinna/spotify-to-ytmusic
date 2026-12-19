file_path = "data.md"

with open(file_path, "r", encoding="utf-8") as file:
    lines = file.readlines()

data = [line.strip() for line in lines if line.strip()]

file_write_path = "cleaned_data.md"
# second_half = []

with open(file_write_path, "w", encoding="utf-8") as file:
    for line in data:
        # _, splitted_line, second_line = line.split("CS")
        splitted_line = line.split(" ")[4:]

        # splitted_line = splitted_line.strip().split(" ")[4:]
        # splitted_line = splitted_line
        splitted_line.pop()

        # second_half.append(second_line.strip())
        file.write(" ".join(splitted_line) + "\n")

    # for line in second_half:
    #     line = line.split(" ")[1:]
    #     if line : line.pop()
    #     file.write(" ".join(line) + "\n")