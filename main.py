from pathlib import Path
from tkinter import END, E, W, N, S, StringVar, Listbox, messagebox
import sqlite3
import sys

import customtkinter
import pandas as pd

import sql_queries


# Resolve asset paths relative to this file so the application works no
# matter which directory it is launched from (fixes the fragile relative
# "./assets/..." paths).
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "assets" / "books.db"
CSV_PATH = BASE_DIR / "assets" / "books.csv"
ICON_PATH = BASE_DIR / "assets" / "books.ico"
# Columns actually used from the CSV; ignoring any extra/unnamed trailing
# column (the source file has a trailing comma that pandas would otherwise
# turn into an "Unnamed: 4" column).
CSV_COLUMNS = ["title", "author", "rating", "isbn"]


class BookSearchEngine:
    """A class to encapsulate the functionality of a desktop application
    designed for searching, viewing, adding, updating, and deleting book
    records using a GUI. It interfaces with an SQLite database to perform
    data operations, providing users with a visually appealing and
    functional platform for managing their book collection.
    """

    def __init__(self):
        """Initializes an instance of the BookSearchEngine class"""
        # Establish a connection to the SQLite database. The path is resolved
        # relative to this file so it works from any working directory.
        try:
            self.conn = sqlite3.connect(database=str(DB_PATH))
        except sqlite3.Error as exc:
            messagebox.showerror(
                "Database Error",
                f"Could not open the book database at:\n{DB_PATH}\n\n{exc}",
            )
            sys.exit(1)
        # Create a cursor object from the database connection to execute SQL
        # commands, and make sure the schema itself is persisted.
        self.cur = self.conn.cursor()
        self.cur.execute(sql_queries.CREATE_TABLE)
        self.conn.commit()
        # No row is selected by default.
        self.selected_row = None
        # The records currently shown in the list box. This is kept in sync
        # with the list box so a selected display row can be mapped back to
        # the underlying database record (including its ID), instead of
        # parsing the rendered text.
        self.current_records = []

    def seed_if_empty(self):
        """Loads the default records from the CSV file only when the books
        table is empty. This replaces the old behaviour of wiping and
        reloading the database on every start, which discarded all user
        changes."""
        self.cur.execute(sql_queries.COUNT_RECORDS)
        if self.cur.fetchone()[0] == 0:
            self.reset()

    def reset(self):
        """Method to reset the book database to a predefined state. It clears
        all existing records in the 'books' table and then populates it with
        the data from the CSV file. The changes are committed to the database.
        """
        # Execute the SQL command to delete all records in the 'books' table
        self.cur.execute(sql_queries.TRUNCATE_TABLE)
        # Read book data from the CSV file into a pandas DataFrame, using only
        # the columns we care about.
        try:
            books_df = pd.read_csv(CSV_PATH, usecols=CSV_COLUMNS)
        except FileNotFoundError:
            messagebox.showerror(
                "Missing File", f"Could not find the book data file:\n{CSV_PATH}"
            )
            self.conn.rollback()
            return
        # Coerce the rating column to numeric so that any malformed rows (for
        # example author names containing commas) become NULL instead of
        # writing non-numeric text into the Rating column.
        books_df["rating"] = pd.to_numeric(books_df["rating"], errors="coerce")
        # Build the records to insert, converting missing ratings to None.
        records = []
        for _, row in books_df.iterrows():
            rating = None if pd.isna(row["rating"]) else float(row["rating"])
            records.append((row["title"], row["author"], rating, row["isbn"]))
        # Insert the records and commit them to the database.
        try:
            self.cur.executemany(sql_queries.INSERT_RECORD, records)
            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            messagebox.showerror(
                "Database Error", f"Could not load the book data:\n{exc}"
            )

    def _format_record(self, record):
        """Formats a database record as a readable single line for the list
        box, instead of dumping the raw tuple (which looked ugly and made the
        stored value depend on Tkinter version behaviour)."""
        _id, title, author, rating, isbn = record
        title = "" if title is None else str(title)
        author = "" if author is None else str(author)
        rating_text = "N/A" if rating is None else str(rating)
        isbn_text = "" if isbn is None else str(isbn)
        return f"{title}  |  {author}  |  Rating: {rating_text}  |  ISBN: {isbn_text}"

    def _display_records(self, records):
        """Replaces the list box contents with the given records, keeping an
        internal copy so selections can be mapped back to database rows."""
        self.clear_list_box()
        self.current_records = records
        for record in records:
            self.list_box.insert(END, self._format_record(record))

    def view_all_records(self):
        """Method to retrieve and display all book records from the database
        in the GUI list box."""
        self.cur.execute(sql_queries.VIEW_RECORDS)
        self._display_records(self.cur.fetchall())

    def search_records(self):
        """Method to search the book records in the database based on the
        user input in the GUI entry fields. Title, author and ISBN matches are
        partial and case-insensitive; rating supports partial numeric matches
        (for example '4.5' matches '4.56'). When no criteria are provided, all
        records are displayed rather than leaving the list box empty.
        """
        # Retrieve user input values from GUI entry fields
        title = self.title.get().strip()
        author = self.author.get().strip()
        rating = self.rating.get().strip()
        isbn = self.isbn.get().strip()

        # Initiate empty lists for SQL query conditions and values
        list_conditions = []
        list_entry_values = []

        if title:
            list_conditions.append("LOWER(title) LIKE ?")
            list_entry_values.append(f"%{title.lower()}%")
        if author:
            list_conditions.append("LOWER(author) LIKE ?")
            list_entry_values.append(f"%{author.lower()}%")
        if rating:
            # Match on the rating text so partial values work (e.g. '4.5').
            list_conditions.append("CAST(rating AS TEXT) LIKE ?")
            list_entry_values.append(f"%{rating}%")
        if isbn:
            list_conditions.append("LOWER(isbn) LIKE ?")
            list_entry_values.append(f"%{isbn.lower()}%")

        # Build and run the query, or fall back to showing everything when no
        # criteria were entered.
        if list_conditions:
            query = "SELECT * FROM books WHERE " + " AND ".join(list_conditions)
            self.cur.execute(query, tuple(list_entry_values))
        else:
            self.cur.execute(sql_queries.VIEW_RECORDS)
        self._display_records(self.cur.fetchall())

    def _collect_record(self):
        """Reads and validates the entry fields. Returns a
        (title, author, rating, isbn) tuple, or None when the input is
        invalid (so callers can abort without touching the database)."""
        title = self.title.get().strip()
        author = self.author.get().strip()
        rating_text = self.rating.get().strip()
        isbn = self.isbn.get().strip()

        if not title:
            messagebox.showwarning(
                "Missing Title", "Please provide at least a book title."
            )
            return None
        rating = None
        if rating_text:
            try:
                rating = float(rating_text)
            except ValueError:
                messagebox.showwarning(
                    "Invalid Rating",
                    "Rating must be a number, for example 4.56.",
                )
                return None
        return (title, author, rating, isbn)

    def add_record(self):
        """Method to add a new book record to the database using the data
        entered by the user in the GUI input fields."""
        record = self._collect_record()
        if record is None:
            return
        # Execute the SQL command to add the record, then commit it so the
        # change is actually persisted to the database file.
        try:
            self.cur.execute(sql_queries.INSERT_RECORD, record)
            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            messagebox.showerror(
                "Database Error", f"Could not add the record:\n{exc}"
            )
            return
        # Clear the input fields and refresh the displayed records.
        self.clear_all_entries()
        self.view_all_records()
        messagebox.showinfo("Book Added", "The record has been added successfully.")

    def update_record(self):
        """Method to update the currently selected book record in the
        database with the new data entered by the user in the GUI input
        fields."""
        if self.selected_row is None:
            messagebox.showwarning(
                "No Selection",
                "Please select a record in the list before updating.",
            )
            return
        record = self._collect_record()
        if record is None:
            return
        title, author, rating, isbn = record
        book_id = self.selected_row[0]
        # Update the selected record by its ID, then commit.
        try:
            self.cur.execute(
                sql_queries.UPDATE_RECORD,
                (title, author, rating, isbn, book_id),
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            messagebox.showerror(
                "Database Error", f"Could not update the record:\n{exc}"
            )
            return
        # Reset the selection, clear the fields and refresh the display.
        self.selected_row = None
        self.clear_all_entries()
        self.view_all_records()
        messagebox.showinfo(
            "Book Updated", "The record has been updated successfully."
        )

    def delete_record(self):
        """Method to delete the currently selected book record from the
        database and updates the GUI to reflect the change."""
        if self.selected_row is None:
            messagebox.showwarning(
                "No Selection",
                "Please select a record in the list before deleting.",
            )
            return
        # Deleting is destructive, so confirm with the user first.
        if not messagebox.askyesno(
            "Confirm Delete",
            "Are you sure you want to delete the selected record?",
        ):
            return
        book_id = self.selected_row[0]
        try:
            self.cur.execute(sql_queries.DELETE_RECORD, (book_id,))
            self.conn.commit()
        except sqlite3.Error as exc:
            self.conn.rollback()
            messagebox.showerror(
                "Database Error", f"Could not delete the record:\n{exc}"
            )
            return
        # Reset the selection, clear the fields and refresh the display.
        self.selected_row = None
        self.clear_all_entries()
        self.view_all_records()
        messagebox.showinfo(
            "Book Deleted", "The record has been deleted successfully."
        )

    def clear(self):
        """Method to clear both the list box and all entry fields in the GUI.
        """
        # Clear all entry fields in the GUI
        self.clear_all_entries()
        # Clear all items in the list box and reset the selection state
        self.clear_list_box()

    def get_selected_row(self, event):
        """Event method to handle the selection of a row in the list box
        component. The selected display row is mapped back to its database
        record via the internal record list, and the entry fields are filled
        with its data so it can be viewed or updated."""
        selection = self.list_box.curselection()
        if not selection:
            return
        index = selection[0]
        if index >= len(self.current_records):
            return
        # Use the stored database record (which includes the ID) rather than
        # parsing the rendered list box text.
        self.selected_row = self.current_records[index]
        _id, title, author, rating, isbn = self.selected_row
        # Input data from the selected record into each corresponding field.
        self.clear_all_entries()
        self.title.set("" if title is None else str(title))
        self.author.set("" if author is None else str(author))
        self.rating.set("" if rating is None else str(rating))
        self.isbn.set("" if isbn is None else str(isbn))

    def clear_list_box(self):
        """Method to clear all the contents of the list box and reset the
        selection state."""
        # Clear all items from the list box
        self.list_box.delete(0, END)
        # Reset the selection state
        self.selected_row = None
        self.current_records = []

    def clear_all_entries(self):
        """Method to clear all the entry fields."""
        # Clear the title, author, rating and isbn entry fields
        self.title.set("")
        self.author.set("")
        self.rating.set("")
        self.isbn.set("")

    def run(self):
        """Method to run the main GUI for the Book Search Engine application.
        It sets up the interface window, labels, entry fields, list box,
        scrollbars, and buttons for user interaction, and configures all
        visual elements using the customtkinter library and binds functions
        to buttons and other interactive components.
        """
        # Create a new window using the CTk class from the customtkinter ...
        # ...module
        window = customtkinter.CTk(fg_color="#2B2D31")
        # Set the title of the window
        window.title("Book Search Engine")
        # Set the size of the window
        window.geometry("700x610")
        # Set the window icon (skip silently if the icon file is unavailable)
        try:
            window.iconbitmap(str(ICON_PATH))
        except Exception:
            pass
        # Set dark mode
        customtkinter.set_appearance_mode("dark")
        # Set default color theme
        customtkinter.set_default_color_theme("blue")

        # Create a frame to hold entry fields within the main window
        frame_entries = customtkinter.CTkFrame(master=window,
                                               fg_color="#2B2D31")
        # Position the frame on the window
        frame_entries.pack(pady=30)

        # Create a label for the title entry field
        title_label = customtkinter.CTkLabel(
            master=frame_entries,
            text="Title",
            font=("sans-serif", 14),
            text_color="#CCCCCC",
        )
        # Position the label inside the frame and align it to the right
        title_label.grid(row=0, column=0, padx=10, sticky=E)

        # Create a StringVar object to store the Title input text
        self.title = StringVar(master=window)
        # Create an entry field for title with custom styling
        self.title_entry = customtkinter.CTkEntry(
            master=frame_entries,
            textvariable=self.title,
            fg_color="#313338",
            text_color="#BABCBE",
            width=250,
            height=40,
            border_width=1,
        )
        # Position the entry appropriately inside the frame
        self.title_entry.grid(row=0, column=1, padx=10, pady=10)

        # Create a label for the author entry field
        author_label = customtkinter.CTkLabel(
            master=frame_entries,
            text="Author",
            font=("sans-serif", 14),
            text_color="#CCCCCC",
        )
        # Position the label inside the frame and align it to the right
        author_label.grid(row=0, column=2, padx=10, sticky=E)

        # Create a StringVar object to store the Author input text
        self.author = StringVar(master=window)
        # Create an entry field for author with custom styling
        self.author_entry = customtkinter.CTkEntry(
            master=frame_entries,
            textvariable=self.author,
            fg_color="#313338",
            text_color="#BABCBE",
            width=250,
            height=40,
            border_width=1,
        )
        # Position the entry appropriately inside the frame
        self.author_entry.grid(row=0, column=3, padx=10, pady=10)

        # Create a label for the rating entry field
        rating_label = customtkinter.CTkLabel(
            master=frame_entries,
            text="Rating",
            font=("sans-serif", 14),
            text_color="#CCCCCC",
        )
        # Position the label inside the frame and align it to the right
        rating_label.grid(row=1, column=0, padx=10, sticky=E)

        # Create a StringVar object to store the Rating input text
        self.rating = StringVar(master=window)
        # Create an entry field for rating with custom styling
        self.rating_entry = customtkinter.CTkEntry(
            master=frame_entries,
            textvariable=self.rating,
            fg_color="#313338",
            text_color="#BABCBE",
            width=250,
            height=50,
            border_width=1,
        )
        # Position the entry appropriately inside the frame
        self.rating_entry.grid(row=1, column=1, padx=10, pady=10)

        # Create a label for the isbn entry field
        ISBN_label = customtkinter.CTkLabel(
            master=frame_entries,
            text="ISBN",
            font=("sans-serif", 14),
            text_color="#CCCCCC",
        )
        # Position the label inside the frame and align it to the right
        ISBN_label.grid(row=1, column=2, padx=10, sticky=E)

        # Create a StringVar object to store the ISBN input text
        self.isbn = StringVar(master=window)
        # Create an entry field for ISBN with custom styling
        self.ISBN_entry = customtkinter.CTkEntry(
            master=frame_entries,
            textvariable=self.isbn,
            fg_color="#313338",
            text_color="#BABCBE",
            width=250,
            height=50,
            border_width=1,
        )
        # Position the entry appropriately inside the frame
        self.ISBN_entry.grid(row=1, column=3, padx=10, pady=10)

        # Create a second frame for managing the data display and buttons
        frame_data_mgmt = customtkinter.CTkFrame(master=window,
                                                 fg_color="#2B2D31")
        # Position the frame below the frame_entries
        frame_data_mgmt.pack()

        # Create a list box for displaying book records, with custom styling
        self.list_box = Listbox(
            master=frame_data_mgmt,
            bg="#313338",
            width=64,
            height=23,
            bd=1,
            font=("sans-serif", 12),
            fg="#BABCBE",
            relief="flat",
            selectbackground="#5865f2",
        )
        # Position the list box inside the second frame
        self.list_box.grid(row=0, column=0, rowspan=6)

        # Create a horizontal scrollbar for the list box
        x_scrollbar = customtkinter.CTkScrollbar(
            master=frame_data_mgmt,
            orientation="horizontal",
            command=self.list_box.xview,
        )
        # Position the horizontal scrollbar to the bottom of the list box
        x_scrollbar.grid(row=7, column=0, sticky=W + E + N)
        # Create a vertical scrollbar for the list box
        y_scrollbar = customtkinter.CTkScrollbar(
            master=frame_data_mgmt,
            orientation="vertical",
            command=self.list_box.yview,
        )
        # Position the vertical scrollbar to the right of the list box
        y_scrollbar.grid(row=0, column=1, rowspan=6, sticky=N + S + W)
        # Configure the list box to link to the horizontal and vertical ...
        # ...scrollbars
        self.list_box.configure(
            xscrollcommand=x_scrollbar.set, yscrollcommand=y_scrollbar.set
        )

        # Bind the list box selection change event to the ...
        # ...get_selected_row method
        self.list_box.bind("<<ListboxSelect>>", self.get_selected_row)

        # Set up a button that displays all records in the list box
        view_all_button = customtkinter.CTkButton(
            master=frame_data_mgmt,
            text="View All",
            fg_color="#5865f2",
            hover_color="#2133ee",
            height=40,
            command=self.view_all_records,
        )
        # Position the button appropriately inside the second frame
        view_all_button.grid(row=0, column=2, padx=10)

        # Set up a button that searches for the records meeting attribute ...
        # ...conditions
        search_button = customtkinter.CTkButton(
            master=frame_data_mgmt,
            text="Search",
            fg_color="#5865f2",
            hover_color="#2133ee",
            height=40,
            command=self.search_records,
        )
        # Position the button appropriately inside the second frame
        search_button.grid(row=1, column=2, padx=10)

        # Set up a button that adds a new book record to the database
        add_button = customtkinter.CTkButton(
            master=frame_data_mgmt,
            text="Add",
            fg_color="#5865f2",
            hover_color="#2133ee",
            height=40,
            command=self.add_record,
        )
        # Position the button appropriately inside the second frame
        add_button.grid(row=2, column=2, padx=10)

        # Set up a button that updates an existing book record
        update_button = customtkinter.CTkButton(
            master=frame_data_mgmt,
            text="Update",
            fg_color="#5865f2",
            hover_color="#2133ee",
            height=40,
            command=self.update_record,
        )
        # Position the button appropriately inside the second frame
        update_button.grid(row=3, column=2, padx=10)

        # Set up a button that deletes a record from the database
        delete_button = customtkinter.CTkButton(
            master=frame_data_mgmt,
            text="Delete",
            fg_color="#5865f2",
            hover_color="#2133ee",
            height=40,
            command=self.delete_record,
        )
        # Position the button appropriately inside the second frame
        delete_button.grid(row=4, column=2, padx=10)

        # Set up a button that clears all the entry values and displayed ...
        # ...data on GUI
        clear_button = customtkinter.CTkButton(
            master=frame_data_mgmt,
            text="Clear",
            fg_color="#5865f2",
            hover_color="#2133ee",
            height=40,
            command=self.clear,
        )
        # Position the button appropriately inside the second frame
        clear_button.grid(row=5, column=2, padx=10)

        # Start the tkinter event loop, which keeps the application ...
        # ...running and handles user interactions. The database connection
        # ...is closed afterwards (or if the loop raises) via finally.
        try:
            window.mainloop()
        finally:
            # Close the database connection when the application is closed
            self.conn.close()


# Check if this script is being run directly (and not imported as a module)
if __name__ == "__main__":
    # Instantiate the book search engine application
    engine = BookSearchEngine()
    # Seed the database with default data only if it is empty, so user
    # changes are preserved across restarts.
    engine.seed_if_empty()
    # Start the GUI and the application's event loop
    engine.run()
