import pyopenms as oms
import matplotlib.pyplot as plt
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from PIL import Image, ImageTk
import os
import csv
import pandas as pd
import threading


base_filepath = "mzMLfiles"
search_sheet_data = []  
global_verbose = None
global_save_images = None
images_save_path = "images"
default_csv_path = "default_searches.csv"



def load_rt_adjustments():
    """
    Load manual RT adjustments from rt_manual_adjustments.csv (if exists).
    Returns a dictionary keyed by (filename, peak_name).
    """
    adj_file = "rt_manual_adjustments.csv"
    if not os.path.exists(adj_file):
        return {}
    df = pd.read_csv(adj_file)
    adjustments = {}
    for _, row in df.iterrows():
        key = (row["filename"], row["peak_name"])
        adjustments[key] = {
            "rt_start": float(row["rt_start"]),
            "rt_end": float(row["rt_end"])
        }
    return adjustments


def extract_highest_intensity_in_ion_range(spectrum, mz_start, mz_end):
    intensity = 0.0
    all_mz = spectrum.get_mz_array().tolist()
    all_intensities = spectrum.get_intensity_array().tolist()
    for mz, inten in zip(all_mz, all_intensities):
        if mz_start <= mz <= mz_end:
            intensity = max(intensity, inten)
    return intensity

def search_all_regions_in_file(filepath, searches, adjustments, add_log=None):
    exp = oms.MSExperiment()
    oms.MzMLFile().load(filepath, exp)

    demuxed_spectra = {"FT": []}
    for spectrum in exp.getSpectra():
        if spectrum.getMSLevel() == 1:
            demuxed_spectra["FT"].append(spectrum)
        elif spectrum.getMSLevel() == 2:
            for precursor in spectrum.getPrecursors():
                precursor_mz = int(round(precursor.getMZ()))
                key = f"IT-{precursor_mz}"
                demuxed_spectra.setdefault(key, []).append(spectrum)

    integrator = oms.PeakIntegrator()
    params = integrator.getParameters()
    params.setValue("integration_type", "trapezoid")
    integrator.setParameters(params)

    results = {}

    for search in searches:
        chrom = oms.MSChromatogram()
        mz_start = float(search["mz_start"])
        mz_end = float(search["mz_end"])
        filename = os.path.basename(filepath)
        key = (filename, search["peak_name"])
        if key in adjustments:
            rt_start = adjustments[key]["rt_start"] * 60
            rt_end = adjustments[key]["rt_end"] * 60
        else:
            rt_start = float(search["rt_start"]) * 60
            rt_end = float(search["rt_end"]) * 60

        detector = search["detector"]
        if detector == "FT":
            scan_type = "FT"
        else:
            scan_type = f"IT-{int(float(search['precursor']))}"
        if scan_type not in demuxed_spectra:
            continue

        rts = [spectrum.getRT() for spectrum in demuxed_spectra[scan_type]]
        ints = [extract_highest_intensity_in_ion_range(spectrum, mz_start, mz_end) for spectrum in demuxed_spectra[scan_type]]
        chrom.set_peaks([rts, ints])
        area = integrator.integratePeak(chrom, rt_start, rt_end).area
        results[search["peak_name"]] = area

        if add_log and global_verbose and global_verbose.get() == 1:
            add_log(f"      Peak {search['peak_name']}: Area = {area:.2f} (RT window {rt_start/60:.2f}–{rt_end/60:.2f} min)")
        

        if global_save_images and global_save_images.get():
            rts_min = [rt / 60 for rt in rts]
            rt_start_min = rt_start / 60
            rt_end_min = rt_end / 60
            peak_rts_within = [(rt, inten) for rt, inten in zip(rts_min, ints) if rt_start_min <= rt <= rt_end_min]
            apex_rt, apex_intensity = (max(peak_rts_within, key=lambda x: x[1]) if peak_rts_within else (None, None))

            plt.clf()
            plt.plot(rts_min, ints)
            plt.xlabel("Retention Time (min)")
            plt.ylabel("Intensity")
            plt.title(search["peak_name"] + " " + os.path.basename(filepath), fontsize=10)
            plt.fill_between(rts_min, ints, where=[(rt_start_min <= rt <= rt_end_min) for rt in rts_min], color='lightblue', alpha=0.5)

            if apex_rt is not None:
                label_text = f"RT: {apex_rt:.2f} min, Area: {area:.2f}"
                plt.annotate(label_text, xy=(apex_rt, apex_intensity), xytext=(apex_rt + 0.1, apex_intensity + 0.05 * apex_intensity),
                             arrowprops=dict(arrowstyle="->", color='black'), fontsize=8)
                plt.xlim([apex_rt - 1.5, apex_rt + 1.5])

            if not os.path.exists(images_save_path):
                os.makedirs(images_save_path)

            if detector == "FT":
                suffix = f"FT-{mz_start:.2f}"
            else:
                precursor_int = int(float(search["precursor"]))
                product_int = int(mz_start + 1)
                suffix = f"IT-{precursor_int}-{product_int}"

            filename = f"{os.path.basename(filepath)}_{search['peak_name']}_{suffix}.jpg"
            plt.savefig(os.path.join(images_save_path, filename))

    return results

def show_progress_window(total_tasks):
    """Create a window with progress bar and log area."""
    win = tk.Toplevel()
    win.title("Processing Data")

    tk.Label(win, text="Progress:").pack(anchor="w")
    progress = ttk.Progressbar(win, length=400, mode="determinate")
    progress.pack(fill="x", padx=5, pady=5)
    progress["maximum"] = total_tasks
    progress["value"] = 0

    tk.Label(win, text="Log:").pack(anchor="w")
    log_text = tk.Text(win, height=15, width=80, state="disabled", wrap="word")
    log_text.pack(fill="both", expand=True, padx=5, pady=5)

    scrollbar = tk.Scrollbar(win, command=log_text.yview)
    scrollbar.pack(side="right", fill="y")
    log_text.configure(yscrollcommand=scrollbar.set)

    def add_log(msg):
        log_text.configure(state="normal")
        log_text.insert("end", msg + "\n")
        log_text.see("end")
        log_text.configure(state="disabled")

    return win, progress, add_log


def run_integration(filenames, search_data):
    adjustments = load_rt_adjustments()
    total_tasks = len(filenames)

    win, progress, add_log = show_progress_window(total_tasks)

    def worker():
        results = {}
        for idx, fname in enumerate(filenames, start=1):
            full_path = os.path.join(base_filepath, fname)

            # schedule GUI updates
            win.after(0, add_log, f"Processing file {idx}/{total_tasks}: {fname}")
            try:
                file_results = search_all_regions_in_file(full_path, search_data, adjustments, add_log=add_log)
                results[fname] = file_results
                win.after(0, add_log, f"   {len(file_results)} peaks integrated")
            except Exception as e:
                results[fname] = {}
                win.after(0, add_log, f"   ERROR processing {fname}: {e}")

            win.after(0, progress.config, {"value": idx})

        # Save results at the end
        out_lines = ["peak_name\t" + "\t".join(filenames)]
        for search in search_data:
            row = [search["peak_name"]] + [str(results[f].get(search["peak_name"], "NA")) for f in filenames]
            out_lines.append("\t".join(row))

        with open("results.tsv", "w") as out:
            out.write("\n".join(out_lines))

        win.after(0, add_log, "Integration complete. Results written to results.tsv")
        win.after(0, lambda: messagebox.showinfo("Done", "Integration complete. Results written to results.tsv"))

        
    # <-- THIS is what makes the worker actually run
    threading.Thread(target=worker, daemon=True).start()
            
def show_images_window():
    win = tk.Toplevel()
    win.title("Integrated Peak Images Viewer")

    label = tk.Label(win, text="Filter by Detector:")
    label.pack()

    filter_var = tk.StringVar(value="All")
    filter_menu = ttk.Combobox(win, textvariable=filter_var)
    filter_menu['values'] = ["All"] + sorted([
        fname.split("_")[-1].replace(".jpg", "")
        for fname in os.listdir(images_save_path)
        if fname.endswith(".jpg")
    ])
    filter_menu.pack()

    canvas = tk.Canvas(win, width=600, height=400)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    scrollbar = tk.Scrollbar(win, orient="vertical", command=canvas.yview)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    canvas.configure(yscrollcommand=scrollbar.set)

    image_frame = tk.Frame(canvas)
    canvas.create_window((0, 0), window=image_frame, anchor='nw')

    def load_images():
        for widget in image_frame.winfo_children():
            widget.destroy()

        selected = filter_var.get()
        for fname in sorted(os.listdir(images_save_path)):
            if not fname.endswith(".jpg"):
                continue
            suffix = fname.split("_")[-1].replace(".jpg", "")
            if selected != "All" and selected not in suffix:
                continue

            img_path = os.path.join(images_save_path, fname)
            img = Image.open(img_path)
            img.thumbnail((500, 400))
            img_tk = ImageTk.PhotoImage(img)

            label = tk.Label(image_frame, image=img_tk)
            label.image = img_tk
            label.pack(padx=5, pady=5)

            caption = tk.Label(image_frame, text=fname)
            caption.pack()

        image_frame.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox("all"))

    filter_menu.bind("<<ComboboxSelected>>", lambda event: load_images())
    load_images()

def gui_menu():
    global global_verbose
    global global_save_images

    root = tk.Tk()
    root.title("MS Peak Integrator v1 by Eylan Yutuc")

    global_verbose = tk.IntVar(root, 0)
    global_save_images = tk.IntVar(root, 0)

    tk.Label(root, text="MzML Files in 'data/' directory:").grid(column=0, row=0, columnspan=5)
    files_listbox = tk.Listbox(root, width=60, height=10, selectmode=tk.EXTENDED)
    files_listbox.grid(column=0, row=1, columnspan=5)
    filenames = sorted([f for f in os.listdir(base_filepath) if f.endswith(".mzML")])
    for f in filenames:
        files_listbox.insert(tk.END, f)

    tk.Label(root, text="Search Table:").grid(column=0, row=2, columnspan=5)
    table_frame = ttk.Frame(root)
    table_frame.grid(column=0, row=3, columnspan=5)

    columns = ["peak_name", "detector", "precursor", "mz_start", "mz_end", "rt_start", "rt_end"]
    tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=10)
    for col in columns:
        tree.heading(col, text=col)
        tree.column(col, width=100)
    tree.grid(row=0, column=0, columnspan=4)

    def on_double_click(event):
        region = tree.identify("region", event.x, event.y)
        if region != "cell":
            return
        column = tree.identify_column(event.x)
        row = tree.identify_row(event.y)
        if not row or not column:
            return

        x, y, width, height = tree.bbox(row, column)
        col_index = int(column[1:]) - 1
        item = tree.item(row)
        old_value = item['values'][col_index]

        entry = tk.Entry(table_frame)
        entry.insert(0, old_value)
        entry.place(x=x, y=y, width=width, height=height)
        entry.focus()

        def save_edit(event):
            new_value = entry.get()
            item_values = list(tree.item(row, 'values'))
            item_values[col_index] = new_value
            tree.item(row, values=item_values)
            entry.destroy()

        entry.bind("<Return>", save_edit)
        entry.bind("<FocusOut>", lambda e: entry.destroy())

    tree.bind("<Double-1>", on_double_click)

    def add_row():
        default = ("peak", "FT", "0", "100.0", "101.0", "0.0", "600.0")
        tree.insert("", tk.END, values=default)

    def delete_selected():
        for sel in tree.selection():
            tree.delete(sel)

    def save_search_table():
        data = extract_table_data()
        with open(default_csv_path, mode='w', newline='') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=columns)
            writer.writeheader()
            for row in data:
                writer.writerow(row)
        messagebox.showinfo("Saved", f"Search table saved to {default_csv_path}")

    def load_search_table():
        if not os.path.exists(default_csv_path):
            messagebox.showerror("Error", f"No file found at {default_csv_path}")
            return
        tree.delete(*tree.get_children())
        with open(default_csv_path, newline='') as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                tree.insert("", tk.END, values=[row[col] for col in columns])

    tk.Button(table_frame, text="Add Row", command=add_row).grid(row=1, column=0)
    tk.Button(table_frame, text="Delete Selected", command=delete_selected).grid(row=1, column=1)
    tk.Button(table_frame, text="Save Table", command=save_search_table).grid(row=1, column=2)
    tk.Button(table_frame, text="Load Table", command=load_search_table).grid(row=1, column=3)

    tk.Checkbutton(root, text="Detailed Logging", variable=global_verbose).grid(column=0, row=4, sticky="w")
    tk.Checkbutton(root, text="Save Images", variable=global_save_images).grid(column=1, row=4, sticky="w")

    def extract_table_data():
        data = []
        for row in tree.get_children():
            values = tree.item(row)['values']
            data.append({
                "peak_name": values[0],
                "detector": values[1],
                "precursor": values[2],
                "mz_start": values[3],
                "mz_end": values[4],
                "rt_start": values[5],
                "rt_end": values[6],
            })
        return data

    def run_all():
        run_integration(filenames, extract_table_data())

    def run_selected():
        selected = [files_listbox.get(i) for i in files_listbox.curselection()]
        run_integration(selected, extract_table_data())

    tk.Button(root, text="Run All", command=run_all).grid(column=0, row=5, sticky="we")
    tk.Button(root, text="Run Selected", command=run_selected).grid(column=1, row=5, sticky="we")
    tk.Button(root, text="Show Peak Images", command=show_images_window).grid(column=0, row=6, sticky="we")
    tk.Button(root, text="m/z Calculator", command=lambda: show_mz_calculator(tree)).grid(column=3, row=5, sticky="we")
    tk.Button(root, text="Manual RT Adjust", command=lambda: show_rt_adjustment_window_v2(tree, [files_listbox.get(i) for i in files_listbox.curselection() or range(files_listbox.size())])).grid(column=1, row=6, sticky="we")
    tk.Button(root, text="Quit", command=root.destroy).grid(column=0, row=7, sticky="we")

    if os.path.exists(default_csv_path):
        load_search_table()
    else:
        for entry in default_searches:
            tree.insert("", tk.END, values=entry)

    root.mainloop()

def show_mz_calculator(tree):
    win = tk.Toplevel()
    win.title("m/z Calculator Tool")

    calc_columns = ["name", "central_mass", "ppm", "mz_start", "mz_end"]
    calc_tree = ttk.Treeview(win, columns=calc_columns, show="headings", height=10)
    for col in calc_columns:
        calc_tree.heading(col, text=col)
        calc_tree.column(col, width=120)
    calc_tree.grid(row=0, column=0, columnspan=5)

    default_calcs = [
        ("Acetic_acid", 174.1237, 10),
        ("Acetic_acid_D3", 177.1425, 10),
        ("Propanoic_acid", 188.1394, 10),
        ("Propanoic_acid_D3", 191.1582, 10),
        ("Butanoic_acid", 202.1550, 10),
        ("Butanoic_acid_D3", 205.1738, 10),
        ("Pentanoic_acid", 216.1706, 10),
        ("Pentanoic_acid_D9", 225.2271, 10),
        ("Hexanoic_acid", 230.1863, 10),
        ("Hexanoic_acid_D3", 233.2051, 10)
    ]

    def calc_bounds(mass, ppm):
        delta = mass * ppm * 1e-6
        return round(mass - delta, 4), round(mass + delta, 4)

    def refresh_table():
        """Repopulate from default_calcs list."""
        for row in calc_tree.get_children():
            calc_tree.delete(row)
        for name, mass, ppm in default_calcs:
            mz_start, mz_end = calc_bounds(mass, ppm)
            calc_tree.insert("", tk.END, values=(name, f"{mass:.4f}", str(ppm), f"{mz_start:.4f}", f"{mz_end:.4f}"))

    def insert_to_search_table():
        """Push current calc table rows into main search tree as FT entries."""
        for item in calc_tree.get_children():
            values = calc_tree.item(item)['values']
            name, mass, ppm, mz_start, mz_end = values
            row_data = (name, "FT", "0", mz_start, mz_end, "0.0", "5.0")
            tree.insert("", tk.END, values=row_data)

    def on_double_click_calc(event):
        region = calc_tree.identify("region", event.x, event.y)
        if region != "cell": 
            return
        column = calc_tree.identify_column(event.x)
        row = calc_tree.identify_row(event.y)
        if not row or not column: 
            return

        x, y, width, height = calc_tree.bbox(row, column)
        col_index = int(column[1:]) - 1
        item = calc_tree.item(row)
        old_value = item['values'][col_index]

        entry = tk.Entry(win)
        entry.insert(0, old_value)
        entry.place(x=x, y=y, width=width, height=height)
        entry.focus()

        def save_edit(event):
            new_value = entry.get()
            item_values = list(calc_tree.item(row, 'values'))
            item_values[col_index] = new_value
            try:
                mass = float(item_values[1])
                ppm = float(item_values[2])
                mz_start, mz_end = calc_bounds(mass, ppm)
                item_values[3] = f"{mz_start:.4f}"
                item_values[4] = f"{mz_end:.4f}"
            except ValueError:
                pass
            calc_tree.item(row, values=item_values)
            entry.destroy()

        entry.bind("<Return>", save_edit)
        entry.bind("<FocusOut>", lambda e: entry.destroy())

    calc_tree.bind("<Double-1>", on_double_click_calc)

    # ---- NEW: Export / Import helpers for m/z calculator ----

    def export_mz_calculator_csv():
        """Export current calculator table to mz_calculator.csv in root."""
        rows = []
        for item in calc_tree.get_children():
            vals = calc_tree.item(item)['values']
            # Ensure we always have 5 columns
            if len(vals) != 5:
                continue
            rows.append({
                "name": vals[0],
                "central_mass": vals[1],
                "ppm": vals[2],
                "mz_start": vals[3],
                "mz_end": vals[4],
            })
        try:
            with open("mz_calculator.csv", "w", newline="") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=["name", "central_mass", "ppm", "mz_start", "mz_end"]
                )
                writer.writeheader()
                writer.writerows(rows)
            messagebox.showinfo("Exported", "m/z calculator table saved to mz_calculator.csv")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to export mz_calculator.csv:\n{e}")

    def import_mz_calculator_csv():
        """Load mz_calculator.csv from root into the calculator table."""
        if not os.path.exists("mz_calculator.csv"):
            messagebox.showerror("Error", "mz_calculator.csv not found in root folder")
            return
        try:
            with open("mz_calculator.csv", newline="") as f:
                reader = csv.DictReader(f)
                calc_tree.delete(*calc_tree.get_children())
                for row in reader:
                    try:
                        # Central mass and ppm may be strings; we still recompute mz_start/mz_end
                        mass = float(row["central_mass"])
                        ppm = float(row["ppm"])
                        mz_start, mz_end = calc_bounds(mass, ppm)
                        calc_tree.insert(
                            "",
                            tk.END,
                            values=(
                                row["name"],
                                f"{mass:.4f}",
                                str(ppm),
                                f"{mz_start:.4f}",
                                f"{mz_end:.4f}",
                            ),
                        )
                    except Exception:
                        # If row malformed, skip it
                        continue
            messagebox.showinfo("Imported", "m/z calculator table loaded from mz_calculator.csv")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to import mz_calculator.csv:\n{e}")

    # -------------------------------------------------------

    tk.Button(win, text="Recalculate Table", command=refresh_table).grid(row=1, column=0, sticky="we")
    tk.Button(win, text="Insert into Search Table", command=insert_to_search_table).grid(row=1, column=1, sticky="we")
    tk.Button(win, text="Export to CSV", command=export_mz_calculator_csv).grid(row=1, column=2, sticky="we")
    tk.Button(win, text="Import from CSV", command=import_mz_calculator_csv).grid(row=1, column=3, sticky="we")
    tk.Button(win, text="Close", command=win.destroy).grid(row=1, column=4, sticky="we")

    refresh_table()

# Optional fallback default_searches if CSV missing
default_searches = [
    {"peak_name": "Acetic_acid", "detector": "FT", "precursor": "0", "mz_start": "173.0", "mz_end": "175.0", "rt_start": "0.0", "rt_end": "5.0"},
    {"peak_name": "Propanoic_acid", "detector": "FT", "precursor": "0", "mz_start": "187.0", "mz_end": "189.0", "rt_start": "0.0", "rt_end": "5.0"},
    {"peak_name": "Butanoic_acid", "detector": "FT", "precursor": "0", "mz_start": "201.0", "mz_end": "203.0", "rt_start": "0.0", "rt_end": "5.0"},
]


def show_rt_adjustment_window(tree, filenames):
    import numpy as np

    win = tk.Toplevel()
    win.title("Manual RT Adjustment Tool")

    file_index = [0]

    def extract_table_data():
        data = []
        for row in tree.get_children():
            values = tree.item(row)['values']
            data.append({
                "peak_name": values[0],
                "detector": values[1],
                "precursor": values[2],
                "mz_start": values[3],
                "mz_end": values[4],
                "rt_start": values[5],
                "rt_end": values[6],
            })
        return data

    canvas = tk.Canvas(win, width=600, height=400)
    canvas.grid(row=0, column=0, columnspan=4)

    fig, ax = plt.subplots(figsize=(6, 3))
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    fig_canvas = FigureCanvasTkAgg(fig, master=win)
    fig_widget = fig_canvas.get_tk_widget()
    fig_widget.grid(row=1, column=0, columnspan=4)

    rt_start_var = tk.StringVar()
    rt_end_var = tk.StringVar()
    peak_label_var = tk.StringVar()

    tk.Label(win, text="RT Start (min):").grid(row=2, column=0)
    tk.Entry(win, textvariable=rt_start_var, width=6).grid(row=2, column=1)
    tk.Label(win, text="RT End (min):").grid(row=2, column=2)
    tk.Entry(win, textvariable=rt_end_var, width=6).grid(row=2, column=3)
    tk.Label(win, textvariable=peak_label_var).grid(row=3, column=0, columnspan=4)

    data = extract_table_data()

    def update_plot():
        search = data[peak_index[0]]
        fname = filenames[file_index[0]]
        filepath = os.path.join(base_filepath, fname)

        mz_start = float(search["mz_start"])
        mz_end = float(search["mz_end"])
        detector = search["detector"]
        precursor = search["precursor"]
        scan_type = "FT" if detector == "FT" else f"IT-{int(float(precursor))}"

        exp = oms.MSExperiment()
        oms.MzMLFile().load(filepath, exp)

        spectra = [s for s in exp.getSpectra() if (s.getMSLevel() == 1 and scan_type == "FT") or
                   (s.getMSLevel() == 2 and scan_type.startswith("IT") and any(int(round(p.getMZ())) == int(float(precursor)) for p in s.getPrecursors()))]

        rts = [s.getRT() / 60 for s in spectra]
        intensities = [extract_highest_intensity_in_ion_range(s, mz_start, mz_end) for s in spectra]

        chrom = oms.MSChromatogram()
        chrom.set_peaks([[rt * 60 for rt in rts], intensities])
        integrator = oms.PeakIntegrator()
        area = integrator.integratePeak(chrom, float(rt_start_var.get()) * 60, float(rt_end_var.get()) * 60).area

        try:
            peak_within = [(rt, inten) for rt, inten in zip(rts, intensities) if float(rt_start_var.get()) <= rt <= float(rt_end_var.get())]
            apex_rt, apex_int = max(peak_within, key=lambda x: x[1]) if peak_within else (None, None)
        except Exception:
            apex_rt, apex_int = None, None

        ax.clear()
        ax.plot(rts, intensities, label="Chromatogram")
        ax.axvspan(float(rt_start_var.get()), float(rt_end_var.get()), color='lightblue', alpha=0.5)
        if apex_rt:
            ax.annotate(f"RT: {apex_rt:.2f} min\nArea: {area:.2f}", xy=(apex_rt, apex_int),
                        xytext=(apex_rt + 0.2, apex_int), arrowprops=dict(arrowstyle="->"))
        ax.set_title(f"{search['peak_name']} | m/z {mz_start}-{mz_end} | File: {fname}")
        ax.set_xlabel("RT (min)")
        ax.set_ylabel("Intensity")
        fig_canvas.draw()
        peak_label_var.set(f"Apex RT: {apex_rt:.2f} min, Area: {area:.2f}" if apex_rt else "No peak in range")

    def save_rt_values():
        search = data[peak_index[0]]
        rt_start = float(rt_start_var.get())
        rt_end = float(rt_end_var.get())
        for row in tree.get_children():
            values = tree.item(row)['values']
            if values[0] == search["peak_name"]:
                values[5] = f"{rt_start:.2f}"
                values[6] = f"{rt_end:.2f}"
                tree.item(row, values=values)
                break
        update_plot()

    def next_file():
        file_index[0] = (file_index[0] + 1) % len(filenames)
        update_plot()

    def prev_file():
        file_index[0] = (file_index[0] - 1) % len(filenames)
        update_plot()

    peak_index = [0]

    def next_peak():
        peak_index[0] = (peak_index[0] + 1) % len(data)
        sync_vars()
        update_plot()

    def prev_peak():
        peak_index[0] = (peak_index[0] - 1) % len(data)
        sync_vars()
        update_plot()

    def sync_vars():
        search = data[peak_index[0]]
        rt_start_var.set(f"{float(search['rt_start']):.2f}")
        rt_end_var.set(f"{float(search['rt_end']):.2f}")

    tk.Button(win, text="<< File", command=prev_file).grid(row=4, column=0)
    tk.Button(win, text="File >>", command=next_file).grid(row=4, column=1)
    tk.Button(win, text="<< Peak", command=prev_peak).grid(row=4, column=2)
    tk.Button(win, text="Peak >>", command=next_peak).grid(row=4, column=3)
    tk.Button(win, text="Save RT", command=save_rt_values).grid(row=5, column=0, columnspan=4)

    sync_vars()
    update_plot()


def show_rt_adjustment_window_v2(tree, filenames):
    import numpy as np
    import pandas as pd
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.patches import Rectangle

    rt_adjustments = {}

        # Load existing adjustments if file exists
    def load_existing_adjustments(filepath="rt_manual_adjustments.csv"):
        nonlocal rt_adjustments
        if os.path.exists(filepath):
            df = pd.read_csv(filepath)
            for _, row in df.iterrows():
                key = (row["filename"], row["peak_name"])
                rt_adjustments[key] = {
                    "rt_start": float(row["rt_start"]),
                    "rt_end": float(row["rt_end"]),
                    "apex_rt": float(row["apex_rt"]),
                    "area": float(row["area"]),
                    "view_start": float(row["view_start"]),
                    "view_end": float(row["view_end"])
                }

    load_existing_adjustments()


    def extract_table_data():
        return [{
            "peak_name": tree.item(row)['values'][0],
            "detector": tree.item(row)['values'][1],
            "precursor": tree.item(row)['values'][2],
            "mz_start": tree.item(row)['values'][3],
            "mz_end": tree.item(row)['values'][4],
            "rt_start": tree.item(row)['values'][5],
            "rt_end": tree.item(row)['values'][6],
        } for row in tree.get_children()]

    data = extract_table_data()

    win = tk.Toplevel()
    win.title("Manual RT Adjustment Tool V2")

    paned = tk.PanedWindow(win, orient=tk.HORIZONTAL)
    paned.pack(fill=tk.BOTH, expand=1)

    left_frame = tk.Frame(paned)
    mid_frame = tk.Frame(paned)
    right_frame = tk.Frame(paned)
    paned.add(left_frame, minsize=200)
    paned.add(mid_frame, minsize=200)
    paned.add(right_frame, stretch="always")

    file_listbox = tk.Listbox(left_frame, exportselection=False, width=40)
    file_listbox.pack(fill=tk.BOTH, expand=True)
    for f in filenames:
        file_listbox.insert(tk.END, f)

    peak_listbox = tk.Listbox(mid_frame, exportselection=False, width=40)
    peak_listbox.pack(fill=tk.BOTH, expand=True)
    for row in data:
        peak_listbox.insert(tk.END, row["peak_name"])

    fig, ax = plt.subplots(figsize=(6, 3))
    canvas = FigureCanvasTkAgg(fig, master=right_frame)
    canvas.get_tk_widget().pack()

    rt_start_var = tk.StringVar()
    rt_end_var = tk.StringVar()
    view_start_var = tk.StringVar()
    view_end_var = tk.StringVar()
    peak_info_var = tk.StringVar()

    input_frame = tk.Frame(right_frame)
    input_frame.pack()

    tk.Label(input_frame, text="RT Start:").grid(row=0, column=0)
    tk.Entry(input_frame, textvariable=rt_start_var, width=6).grid(row=0, column=1)
    tk.Label(input_frame, text="RT End:").grid(row=0, column=2)
    tk.Entry(input_frame, textvariable=rt_end_var, width=6).grid(row=0, column=3)

    tk.Label(input_frame, text="View Start:").grid(row=1, column=0)
    tk.Entry(input_frame, textvariable=view_start_var, width=6).grid(row=1, column=1)
    tk.Label(input_frame, text="View End:").grid(row=1, column=2)
    tk.Entry(input_frame, textvariable=view_end_var, width=6).grid(row=1, column=3)

    tk.Label(input_frame, textvariable=peak_info_var).grid(row=2, column=0, columnspan=4)

    # Global references for interactive handles
    shaded_rect = None
    left_handle = None
    right_handle = None
    drag_mode = None

    def snap_to_nearest(rt_values, target):
        return min(rt_values, key=lambda x: abs(x - target))

    def update_plot(*args):
        nonlocal shaded_rect, left_handle, right_handle

        try:
            file_idx = file_listbox.curselection()[0]
            peak_idx = peak_listbox.curselection()[0]
        except IndexError:
            return

        filename = filenames[file_idx]
        search = data[peak_idx]
        peak_name = search["peak_name"]

        mz_start = float(search["mz_start"])
        mz_end = float(search["mz_end"])
        detector = search["detector"]
        precursor = search["precursor"]
        scan_type = "FT" if detector == "FT" else f"IT-{int(float(precursor))}"
        filepath = os.path.join(base_filepath, filename)

        exp = oms.MSExperiment()
        oms.MzMLFile().load(filepath, exp)

        spectra = [s for s in exp.getSpectra() if (s.getMSLevel() == 1 and scan_type == "FT") or
                   (s.getMSLevel() == 2 and scan_type.startswith("IT") and any(int(round(p.getMZ())) == int(float(precursor)) for p in s.getPrecursors()))]

        rts = [s.getRT() / 60 for s in spectra]
        ints = [extract_highest_intensity_in_ion_range(s, mz_start, mz_end) for s in spectra]

        rt_start = float(rt_start_var.get())
        rt_end = float(rt_end_var.get())

        chrom = oms.MSChromatogram()
        chrom.set_peaks([[rt * 60 for rt in rts], ints])
        integrator = oms.PeakIntegrator()
        area = integrator.integratePeak(chrom, rt_start * 60, rt_end * 60).area
        peak_rts_within = [(rt, inten) for rt, inten in zip(rts, ints) if rt_start <= rt <= rt_end]
        apex_rt, apex_int = max(peak_rts_within, key=lambda x: x[1]) if peak_rts_within else (None, None)

        if apex_rt:
            view_start_var.set(f"{apex_rt - 1:.2f}")
            view_end_var.set(f"{apex_rt + 1:.2f}")

        ax.clear()
        ax.plot(rts, ints)

        # Draw integration region and draggable handles
        shaded_rect = ax.axvspan(rt_start, rt_end, color='lightblue', alpha=0.5)
        left_handle = ax.axvline(rt_start, color='red', linewidth=2, picker=5)
        right_handle = ax.axvline(rt_end, color='red', linewidth=2, picker=5)

        if apex_rt:
            ax.annotate(f"RT: {apex_rt:.2f} min\nArea: {area:.2f}", xy=(apex_rt, apex_int),
                        xytext=(apex_rt + 0.2, apex_int), arrowprops=dict(arrowstyle="->"))
            ax.set_xlim(float(view_start_var.get()), float(view_end_var.get()))
        ax.set_title(f"{peak_name} | {filename} | m/z {mz_start:.2f}-{mz_end:.2f}")
        ax.set_xlabel("RT (min)")
        ax.set_ylabel("Intensity")
        canvas.draw()

        peak_info_var.set(f"Apex RT: {apex_rt:.2f}, Area: {area:.2f}" if apex_rt else "No peak in range")

        rt_adjustments[(filename, peak_name)] = {
            "rt_start": rt_start,
            "rt_end": rt_end,
            "apex_rt": apex_rt if apex_rt else 0.0,
            "area": area,
            "view_start": float(view_start_var.get()) if view_start_var.get() else 0.0,
            "view_end": float(view_end_var.get()) if view_end_var.get() else 0.0
        }

    def on_press(event):
        nonlocal drag_mode
        if event.inaxes != ax:
            return
        rt_start = float(rt_start_var.get())
        rt_end = float(rt_end_var.get())
        if abs(event.xdata - rt_start) < 0.1:
            drag_mode = "left"
        elif abs(event.xdata - rt_end) < 0.1:
            drag_mode = "right"
        elif rt_start < event.xdata < rt_end:
            drag_mode = "middle"
        else:
            drag_mode = None

    def on_motion(event):
        if drag_mode is None or event.inaxes != ax:
            return
        try:
            file_idx = file_listbox.curselection()[0]
            peak_idx = peak_listbox.curselection()[0]
        except IndexError:
            return
        filename = filenames[file_idx]
        search = data[peak_idx]
        precursor = search["precursor"]
        scan_type = "FT" if search["detector"] == "FT" else f"IT-{int(float(precursor))}"
        filepath = os.path.join(base_filepath, filename)
        exp = oms.MSExperiment()
        oms.MzMLFile().load(filepath, exp)
        spectra = [s for s in exp.getSpectra() if (s.getMSLevel() == 1 and scan_type == "FT") or
                   (s.getMSLevel() == 2 and scan_type.startswith("IT") and any(int(round(p.getMZ())) == int(float(precursor)) for p in s.getPrecursors()))]
        rts = [s.getRT() / 60 for s in spectra]

        rt_start = float(rt_start_var.get())
        rt_end = float(rt_end_var.get())
        width = rt_end - rt_start

        if drag_mode == "left":
            new_start = snap_to_nearest(rts, event.xdata)
            if new_start < rt_end:
                rt_start_var.set(f"{new_start:.2f}")
        elif drag_mode == "right":
            new_end = snap_to_nearest(rts, event.xdata)
            if new_end > rt_start:
                rt_end_var.set(f"{new_end:.2f}")
        elif drag_mode == "middle":
            center = (rt_start + rt_end) / 2
            shift = event.xdata - center
            new_start = snap_to_nearest(rts, rt_start + shift)
            new_end = new_start + width
            if new_start >= min(rts) and new_end <= max(rts):
                rt_start_var.set(f"{new_start:.2f}")
                rt_end_var.set(f"{new_end:.2f}")

        update_plot()

    def on_release(event):
        nonlocal drag_mode
        drag_mode = None

    def load_selection(evt):
        try:
            file_idx = file_listbox.curselection()[0]
            peak_idx = peak_listbox.curselection()[0]
        except IndexError:
            return
        filename = filenames[file_idx]
        peak_name = data[peak_idx]["peak_name"]
        key = (filename, peak_name)

        if key in rt_adjustments:
            rt_start_var.set(f"{rt_adjustments[key]['rt_start']:.2f}")
            rt_end_var.set(f"{rt_adjustments[key]['rt_end']:.2f}")
            view_start_var.set(f"{rt_adjustments[key]['view_start']:.2f}")
            view_end_var.set(f"{rt_adjustments[key]['view_end']:.2f}")
        else:
            rt_start_var.set(f"{float(data[peak_idx]['rt_start']):.2f}")
            rt_end_var.set(f"{float(data[peak_idx]['rt_end']):.2f}")
            view_start_var.set("0.00")
            view_end_var.set("2.00")

        update_plot()

    def export_adjustments():
        rows = []
        for (fname, peak), vals in rt_adjustments.items():
            rows.append({
                "filename": fname,
                "peak_name": peak,
                "rt_start": vals["rt_start"],
                "rt_end": vals["rt_end"],
                "apex_rt": vals["apex_rt"],
                "area": vals["area"],
                "view_start": vals["view_start"],
                "view_end": vals["view_end"]
            })
        df = pd.DataFrame(rows)
        df.to_csv("rt_manual_adjustments.csv", index=False)
        messagebox.showinfo("Exported", "Adjustments saved to rt_manual_adjustments.csv")

    tk.Button(right_frame, text="Save RT", command=update_plot).pack(pady=4)
    tk.Button(right_frame, text="Export All", command=export_adjustments).pack(pady=4)

    def import_adjustments():
        filepath = filedialog.askopenfilename(
            title="Select RT Adjustments CSV",
            filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")]
        )
        if filepath:
            load_existing_adjustments(filepath)
            messagebox.showinfo("Imported", f"Adjustments loaded from {filepath}")

    tk.Button(right_frame, text="Import", command=import_adjustments).pack(pady=4)

    tk.Button(right_frame, text="Close", command=win.destroy).pack(pady=4)


    file_listbox.bind("<<ListboxSelect>>", load_selection)
    peak_listbox.bind("<<ListboxSelect>>", load_selection)

    fig.canvas.mpl_connect("button_press_event", on_press)
    fig.canvas.mpl_connect("motion_notify_event", on_motion)
    fig.canvas.mpl_connect("button_release_event", on_release)
   
if __name__ == "__main__":
    gui_menu()
