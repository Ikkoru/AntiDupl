/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Copyright (c) 2002-2018 Yermalayeu Ihar.
*
* Permission is hereby granted, free of charge, to any person obtaining a copy 
* of this software and associated documentation files (the "Software"), to deal
* in the Software without restriction, including without limitation the rights
* to use, copy, modify, merge, publish, distribute, sublicense, and/or sell 
* copies of the Software, and to permit persons to whom the Software is 
* furnished to do so, subject to the following conditions:
*
* The above copyright notice and this permission notice shall be included in 
* all copies or substantial portions of the Software.
*
* THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR 
* IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, 
* FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE 
* AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER 
* LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
* OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
* SOFTWARE.
*/
using System;
using System.Collections.Generic;
using System.Text;
using System.Windows.Forms;

namespace AntiDupl.NET.WinForms
{
    class MainStatusStrip : StatusStrip
    {
        private MainSplitContainer m_mainSplitContainer;
        private Options m_options;

        private ToolStripStatusLabel m_totalLabel;
        private ToolStripStatusLabel m_currentLabel;
        private ToolStripStatusLabel m_selectedLabel;
        // How far the scale marks of the list are measured, shown only while
        // they are being measured.
        private ToolStripStatusLabel m_progressLabel;

        private string m_totalText;
        private string m_currentText;
        private string m_selectedText;

        public MainStatusStrip(MainSplitContainer mainSplitContainer, Options options)
        {
            m_mainSplitContainer = mainSplitContainer;
            m_options = options;
            InitializeComponents();
            UpdateStrings();
            UpdateResults();
        }

        private void InitializeComponents()
        {
            SizingGrip = false;
            ShowItemToolTips = true;
            Visible = m_options.mainFormOptions.statusStripView;

            m_totalLabel = new ToolStripStatusLabel();
            ThemeColors.SetBorder(m_totalLabel);
            m_totalLabel.Margin = new System.Windows.Forms.Padding(0, 2, 1, 0);
            m_totalLabel.TextAlign = System.Drawing.ContentAlignment.MiddleLeft;
            m_totalLabel.AutoSize = false;

            m_currentLabel = new ToolStripStatusLabel();
            ThemeColors.SetBorder(m_currentLabel);
            m_currentLabel.Margin = new System.Windows.Forms.Padding(0, 2, 0, 0);
            m_currentLabel.TextAlign = System.Drawing.ContentAlignment.MiddleLeft;
            m_currentLabel.AutoSize = false;
            
            m_selectedLabel = new ToolStripStatusLabel();
            ThemeColors.SetBorder(m_selectedLabel);
            m_selectedLabel.Margin = new System.Windows.Forms.Padding(0, 2, 0, 0);
            m_selectedLabel.TextAlign = System.Drawing.ContentAlignment.MiddleLeft;
            m_selectedLabel.AutoSize = false;

            m_progressLabel = new ToolStripStatusLabel();
            ThemeColors.SetBorder(m_progressLabel);
            m_progressLabel.Margin = new System.Windows.Forms.Padding(0, 2, 0, 0);
            m_progressLabel.TextAlign = System.Drawing.ContentAlignment.MiddleLeft;
            m_progressLabel.AutoSize = false;
            // Available, not Visible: that reads false while the bar is hidden.
            m_progressLabel.Available = false;

            Items.Add(m_totalLabel);
            Items.Add(m_currentLabel);
            Items.Add(m_selectedLabel);
            Items.Add(m_progressLabel);

            ResumeLayout(false);
            PerformLayout();

            Resources.Strings.OnCurrentChange += new Resources.Strings.CurrentChangeHandler(UpdateStrings);
            m_mainSplitContainer.OnUpdateResults += new MainSplitContainer.UpdateResultsHandler(UpdateResults);
            m_mainSplitContainer.OnSelectedResultsChanged += new MainSplitContainer.SelectedResultsChangedHandler(SelectionChanged);
            m_mainSplitContainer.OnCurrentResultChanged += new MainSplitContainer.CurrentResultChangedHandler(CurrentResultChanged);
            Resize += new EventHandler(OnResize);
            m_mainSplitContainer.resultsListView.ScaleMarks.Measured += UpdateProgress;
            m_mainSplitContainer.resultsListView.PictureMarks.Measured += UpdateProgress;
            m_options.mainFormOptions.OnStatusStripVisibleChange += new Options.VisibleChangeHandler(OnVisibleChanged);
        }

        private void UpdateStrings()
        {
            Strings s = Resources.Strings.Current;

            m_totalText = s.MainStatusStrip_TotalLabel_Text;
            m_currentText = s.MainStatusStrip_CurrentLabel_Text;
            m_selectedText = s.MainStatusStrip_SelectedLabel_Text;

            UpdateResults();
            UpdateProgress();
            OnResize(this, EventArgs.Empty);
        }

        private void UpdateResults()
        {
            {
                StringBuilder builder = new StringBuilder();
                builder.Append(m_totalText);
                int shown = m_mainSplitContainer.resultsListView.GetTotalResultCount();
                int all = m_mainSplitContainer.resultsListView.GetAllResultCount();
                builder.Append(shown == all ? all.ToString() : string.Format(Resources.Strings.Current.MainStatusStrip_Shown_Format, shown, all));
                m_totalLabel.Text = builder.ToString();
            }

            CurrentResultChanged();

            SelectionChanged();
        }

        private void SelectionChanged()
        {
            StringBuilder builder = new StringBuilder();
            builder.Append(m_selectedText);
            int selectedResultCount = m_mainSplitContainer.resultsListView.GetSelectedResultCount();
            if (m_mainSplitContainer.resultsListView.GetTotalResultCount() > 0)
                builder.Append(selectedResultCount);
            else
                builder.Append(0);
            m_selectedLabel.Text = builder.ToString();
        }

        private void OnResize(object sender, EventArgs e)
        {
            // The progress gets a quarter, or room for its longest text up to
            // half, so that the time left isn't cut off in a narrow window.
            int progress = 0;
            if (m_progressLabel.Available)
            {
                Strings s = Resources.Strings.Current;
                string label = s.MainStatusStrip_ScaleMarksLabel_Text;
                if (s.MainStatusStrip_PictureMarksLabel_Text.Length > label.Length)
                    label = s.MainStatusStrip_PictureMarksLabel_Text;
                string longest = label + ScaleMarks.LongestProgressText();
                int room = TextRenderer.MeasureText(longest, m_progressLabel.Font).Width + m_progressLabel.Padding.Horizontal + 8;
                progress = Math.Min(Width / 2, Math.Max(Width / 4, room));
            }
            int column = (Width - progress) / 3;
            m_totalLabel.Width = column;
            m_currentLabel.Width = column;
            m_selectedLabel.Width = column;
            m_progressLabel.Width = progress;
        }

        private void UpdateProgress()
        {
            // The pictures' own marks once the pairs' are done.
            Strings s = Resources.Strings.Current;
            ResultsListView list = m_mainSplitContainer.resultsListView;
            string pairs = list.ScaleMarks.ProgressText(false);
            string progress = pairs ?? list.PictureMarks.ProgressText(false);
            bool visible = progress != null;
            if (visible)
            {
                m_progressLabel.Text = (pairs != null ? s.MainStatusStrip_ScaleMarksLabel_Text : s.MainStatusStrip_PictureMarksLabel_Text) + progress;
                m_progressLabel.ToolTipText = pairs != null ? list.ScaleMarks.ProgressCounts() : list.PictureMarks.ProgressCounts();
            }
            if (visible != m_progressLabel.Available)
            {
                m_progressLabel.Available = visible;
                OnResize(this, EventArgs.Empty);
            }
        }

        private void OnVisibleChanged(bool visible)
        {
            Visible = visible;
        }

        private void CurrentResultChanged()
        {
            StringBuilder builder = new StringBuilder();
            builder.Append(m_currentText);
            builder.Append(m_mainSplitContainer.resultsListView.GetTotalResultCount() > 0 ? m_mainSplitContainer.resultsListView.GetCurrentRowIndex() + 1 : 0);
            m_currentLabel.Text = builder.ToString();
        }
    }
}
