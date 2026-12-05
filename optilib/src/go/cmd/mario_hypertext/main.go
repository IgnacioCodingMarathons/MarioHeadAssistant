package main

import (
	"os"
	"strings"

	qt "github.com/mappu/miqt/qt6"
)

const starterHTML = `<!doctype html>
<html>
<body>
<h1>Hello, Mario!</h1>
</body>
</html>`

func normalizeHTML(value string) string {
	trimmed := strings.TrimSpace(value)
	if trimmed == "" || strings.HasPrefix(strings.ToLower(trimmed), "<!doctype") {
		return trimmed
	}
	return "<!doctype html>\n" + trimmed
}

type editor struct {
	window  *qt.QMainWindow
	input   *qt.QPlainTextEdit
	preview *qt.QTextBrowser
}

func (e *editor) render() {
	e.preview.SetHtml(normalizeHTML(e.input.ToPlainText()))
}

func (e *editor) open() {
	path := qt.QFileDialog_GetOpenFileName4(e.window.QWidget, "Open MarioHypertext file", "", "HTML files (*.html *.htm);;All files (*)")
	if path == "" {
		return
	}
	data, err := os.ReadFile(path)
	if err == nil {
		e.input.SetPlainText(string(data))
	}
}

func (e *editor) save() {
	path := qt.QFileDialog_GetSaveFileName4(e.window.QWidget, "Save MarioHypertext file", "", "HTML files (*.html);;All files (*)")
	if path == "" {
		return
	}
	_ = os.WriteFile(path, []byte(e.input.ToPlainText()), 0644)
}

func main() {
	app := qt.NewQApplication(os.Args)
	window := qt.NewQMainWindow2()
	window.SetWindowTitle("MarioHypertext")
	window.Resize(1100, 720)

	input := qt.NewQPlainTextEdit2()
	input.SetPlaceholderText("Write HTML, CSS, and JavaScript here...")
	input.SetPlainText(starterHTML)
	preview := qt.NewQTextBrowser2()
	preview.SetOpenExternalLinks(true)
	preview.SetReadOnly(true)

	splitter := qt.NewQSplitter2(qt.Horizontal)
	splitter.AddWidget(input.QWidget)
	splitter.AddWidget(preview.QWidget)
	splitter.SetSizes([]int{520, 580})
	window.SetCentralWidget(splitter.QWidget)

	ed := &editor{window: window, input: input, preview: preview}
	input.OnTextChanged(ed.render)
	toolbar := window.AddToolBarWithTitle("MarioHypertext")
	render := toolbar.AddActionWithText("Render")
	open := toolbar.AddActionWithText("Open")
	save := toolbar.AddActionWithText("Save")
	render.OnTriggered(ed.render)
	open.OnTriggered(ed.open)
	save.OnTriggered(ed.save)

	window.Show()
	window.Raise()
	window.ActivateWindow()
	ed.render()
	qt.QApplication_Exec()
	_ = app
}
