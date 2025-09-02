import sys
import os
import re
import xml.etree.ElementTree as ET
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QPushButton, 
                            QFileDialog, QLabel, QLineEdit, QHBoxLayout, QMessageBox, QScrollArea)
from PyQt5.QtCore import Qt

class XMLVariableRemover(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("XML Variable Remover")
        self.setGeometry(100, 100, 500, 400)
        
        # Create main widget and layout
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.main_layout = QVBoxLayout(self.central_widget)
        
        # File selection section
        self.label = QLabel("Select an XML file to remove variables and custom strings")
        self.label.setAlignment(Qt.AlignCenter)
        self.main_layout.addWidget(self.label)
        
        self.select_button = QPushButton("Select XML File")
        self.select_button.clicked.connect(self.select_file)
        self.main_layout.addWidget(self.select_button)
        
        # Scroll area for dynamic string inputs
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_widget = QWidget()
        self.scroll_layout = QVBoxLayout(self.scroll_widget)
        self.scroll_area.setWidget(self.scroll_widget)
        self.main_layout.addWidget(self.scroll_area)
        
        # Initial string input field
        self.string_inputs = []
        self.add_string_input()
        
        # Add string button
        self.add_string_button = QPushButton("+ Add Another String/Variable")
        self.add_string_button.clicked.connect(self.add_string_input)
        self.main_layout.addWidget(self.add_string_button)
        
        # Process button
        self.process_button = QPushButton("Process File")
        self.process_button.clicked.connect(self.process_file)
        self.process_button.setEnabled(False)
        self.main_layout.addWidget(self.process_button)
        
        # Status label
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.main_layout.addWidget(self.status_label)
        
        self.selected_file = None
        
    def add_string_input(self):
        # Create a new input field with a remove button
        input_layout = QHBoxLayout()
        string_input = QLineEdit()
        string_input.setPlaceholderText("Enter variable name (e.g., 'x') or string (e.g., 'example')")
        remove_button = QPushButton("Remove")
        remove_button.clicked.connect(lambda: self.remove_string_input(input_layout, string_input))
        
        input_layout.addWidget(string_input)
        input_layout.addWidget(remove_button)
        self.scroll_layout.addLayout(input_layout)
        self.string_inputs.append((string_input, input_layout))
        
        # Adjust scroll area size
        self.scroll_widget.adjustSize()
        print("Added new input field for string or variable")
        
    def remove_string_input(self, input_layout, string_input):
        if len(self.string_inputs) > 1:  # Keep at least one input field
            self.string_inputs.remove((string_input, input_layout))
            for i in range(input_layout.count()):
                widget = input_layout.itemAt(i).widget()
                if widget:
                    widget.deleteLater()
            self.scroll_layout.removeItem(input_layout)
            input_layout.deleteLater()
            self.scroll_widget.adjustSize()
            print("Removed input field")
        
    def select_file(self):
        file_dialog = QFileDialog(self)
        file_path, _ = file_dialog.getOpenFileName(
            self, "Select XML File", "", "XML Files (*.xml)")
        if file_path:
            self.selected_file = file_path
            self.label.setText(f"Selected: {os.path.basename(file_path)}")
            self.process_button.setEnabled(True)
            self.status_label.setText("")
            print(f"Selected file: {file_path}")
            
    def remove_variables_and_strings(self, xml_file, inputs):
        try:
            # Parse the XML file
            tree = ET.parse(xml_file)
            root = tree.getroot()

            # Separate variables and custom strings
            variables = [inp for inp in inputs if re.match(r'^\w+$', inp)]  # Valid variable names (alphanumeric)
            custom_strings = [inp for inp in inputs if inp not in variables]  # Other strings

            # Function to process text and remove variables and custom strings
            def clean_text(text):
                if text is None:
                    return None
                original_text = text
                # Remove variable declarations
                if variables:
                    # Create regex to match declarations like 'var x = <value>;', 'let y = <value>;'
                    pattern = r'\b(var|let|const)\s+(' + '|'.join(map(re.escape, variables)) + r')\s*=\s*[^;]+;\s*'
                    text = re.sub(pattern, '', text, flags=re.MULTILINE)
                    for var in re.findall(pattern, original_text):
                        print(f"Found and removed variable declaration: {var[1]}")
                # Remove custom strings
                for custom_string in custom_strings:
                    if custom_string:
                        if custom_string in text:
                            print(f"Found '{custom_string}' in text, removing all instances")
                            text = text.replace(custom_string, '')
                        else:
                            print(f"'{custom_string}' not found in text")
                # Clean up extra whitespace
                text = '\n'.join(line.strip() for line in text.splitlines() if line.strip())
                if text != original_text:
                    print(f"Text modified: Removed variables and/or custom strings")
                else:
                    print(f"No changes made to text")
                return text if text.strip() else None

            # Recursively process all elements
            def process_element(element):
                element.text = clean_text(element.text)
                element.tail = clean_text(element.tail)
                for child in element:
                    process_element(child)

            # Process the XML tree
            process_element(root)

            # Generate output filename
            base, ext = os.path.splitext(xml_file)
            output_file = f"{base}_modified{ext}"

            # Save the modified XML
            tree.write(output_file, encoding='utf-8', xml_declaration=True)
            print(f"Processing complete. Modified file saved as: {output_file}")
            return output_file, None
        except ET.ParseError as e:
            print(f"Error: Failed to parse XML file: {e}")
            return None, f"Error parsing XML file: {e}"
        except FileNotFoundError:
            print(f"Error: File {xml_file} not found")
            return None, f"File {xml_file} not found"
        except Exception as e:
            print(f"Error: An unexpected error occurred: {e}")
            return None, f"An error occurred: {e}"

    def process_file(self):
        if not self.selected_file:
            self.status_label.setText("No file selected")
            print("Error: No file selected")
            return
        
        # Collect inputs from input fields
        inputs = [input_field.text().strip() for input_field, _ in self.string_inputs if input_field.text().strip()]
        print(f"Inputs to process: {inputs if inputs else 'None'}")
        
        output_file, error = self.remove_variables_and_strings(self.selected_file, inputs)
        if error:
            self.status_label.setText(error)
            QMessageBox.critical(self, "Error", error)
        else:
            self.status_label.setText(f"Modified file saved as: {os.path.basename(output_file)}")
            QMessageBox.information(self, "Success", 
                                  f"File processed successfully!\nSaved as: {output_file}")

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = XMLVariableRemover()
    window.show()
    sys.exit(app.exec_())