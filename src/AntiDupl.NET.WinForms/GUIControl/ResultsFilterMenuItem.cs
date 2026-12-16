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
using System.Drawing;
using System.Windows.Forms;

namespace AntiDupl.NET.WinForms
{
    /// <summary>
    /// The View menu's copy of the tool bar's list of which pairs the
    /// results list shows: the tool bar can be hidden.
    /// </summary>
    public class ResultsFilterMenuItem : ToolStripMenuItem
    {
        private readonly ResultsListView m_resultsListView;
        private readonly Image m_trueIcon = Resources.Images.GetImageWithCircle(16, 16, 3.5);
        private readonly Image m_falseIcon = Resources.Images.GetNullImage();

        public ResultsFilterMenuItem(ResultsListView resultsListView)
        {
            m_resultsListView = resultsListView;
            foreach (ResultsFilter filter in Enum.GetValues(typeof(ResultsFilter)))
                DropDownItems.Add(InitFactory.MenuItem.Create(null, filter, OnClick));
            UpdateStrings();
            UpdateIcons();
            Resources.Strings.OnCurrentChange += new Resources.Strings.CurrentChangeHandler(UpdateStrings);
            m_resultsListView.OnFilterChange += UpdateIcons;
        }

        /// <summary>The name of a filter in the current language.</summary>
        public static string Name(ResultsFilter filter)
        {
            Strings s = Resources.Strings.Current;
            return filter == ResultsFilter.Unmarked ? s.ResultsFilter_Unmarked_Text :
                filter == ResultsFilter.Marked ? s.ResultsFilter_Marked_Text : s.ResultsFilter_All_Text;
        }

        private void OnClick(object sender, EventArgs e)
        {
            m_resultsListView.Filter = (ResultsFilter)((ToolStripMenuItem)sender).Tag;
        }

        private void UpdateStrings()
        {
            Text = Resources.Strings.Current.ResultsFilter_Title_Text;
            foreach (ToolStripMenuItem item in DropDownItems)
                item.Text = Name((ResultsFilter)item.Tag);
        }

        private void UpdateIcons()
        {
            foreach (ToolStripMenuItem item in DropDownItems)
                item.Image = (ResultsFilter)item.Tag == m_resultsListView.Filter ? m_trueIcon : m_falseIcon;
        }
    }
}
