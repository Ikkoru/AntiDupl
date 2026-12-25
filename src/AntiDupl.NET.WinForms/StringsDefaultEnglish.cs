/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Copyright (c) 2002-2018 Yermalayeu Ihar, 2013-2018 Borisov Dmitry.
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

namespace AntiDupl.NET.WinForms
{
    static public class StringsDefaultEnglish
    {
        static public void CopyTo(Strings s)
        {
            s.Name = "English";
            s.OriginalLanguageName = "English";

            s.OkButton_Text = "OK";
            s.CancelButton_Text = "Cancel";
            s.StopButton_Text = "Stop";
            s.SetDefaultButton_Text = "Set default";

            s.ErrorMessage_FileAlreadyExists = "Can't rename file because file with this name already is exists!";
            s.MainForm_SearchFoldersNotFound = "These folders from the command line don't exist and are left out of the search:\n{0}";
            s.MainForm_IgnoreFoldersNotFound = "These folders to ignore from the command line don't exist and are skipped:\n{0}";
            s.ErrorMessage_SettingsFileUnreadable = "Can't read the settings file\n{0}\n\n{1}\n\nThe default settings are used instead and will be saved to this file when the program closes. A copy of the unreadable file was kept as\n{2}";
            s.ErrorMessage_SettingsFileUnreadableNotCopied = "Can't read the settings file\n{0}\n\n{1}\n\nThe default settings are used instead and will be saved to this file when the program closes. The file could not be copied: to keep it, copy it elsewhere before closing the program.";

            s.WarningMessage_ChangeFileExtension = "Do you really want to change file extension?";

            s.AboutProgramPanel_CopyrightLabel0_Text = "Copyright (c) 2002-2023 Yermalayeu Ihar, ";
            s.AboutProgramPanel_CopyrightLabel1_Text = "2013-2023 Borisov Dmitry,";
            s.AboutProgramPanel_CopyrightLabel2_Text = "2023-2023 Edi61.";
            s.AboutProgramPanel_ComponentLabel_Text = "Component";
            s.AboutProgramPanel_VersionLabel_Text = "Version";

            s.AboutProgramForm_Text = "About program...";

            s.StartFinishForm_LoadImages_Text = "Load file of images";
            s.StartFinishForm_LoadMistakes_Text = "Load file of mistakes";
            s.StartFinishForm_LoadResults_Text = "Load file of results";
            s.StartFinishForm_SaveImages_Text = "Save file of images";
            s.StartFinishForm_SaveMistakes_Text = "Save file of mistakes";
            s.StartFinishForm_SaveResults_Text = "Save file of results";
            s.StartFinishForm_ClearTemporary_Text = "Delete temporary files";

            s.CoreOptionsForm_Text = "Options";

            s.CoreOptionsForm_SearchTabPage_Text = "Search";
            s.CoreOptionsForm_SearchFileTypeGroupBox_Text = "Search types:";
            s.CoreOptionsForm_BmpCheckBox_Text = "BMP";
            s.CoreOptionsForm_GifCheckBox_Text = "GIF";
            s.CoreOptionsForm_JpegCheckBox_Text = "JPEG";
            s.CoreOptionsForm_PngCheckBox_Text = "PNG";
            s.CoreOptionsForm_TiffCheckBox_Text = "TIFF";
            s.CoreOptionsForm_EmfCheckBox_Text = "EMF";
            s.CoreOptionsForm_WmfCheckBox_Text = "WMF";
            s.CoreOptionsForm_ExifCheckBox_Text = "EXIF";
            s.CoreOptionsForm_IconCheckBox_Text = "ICON";
            s.CoreOptionsForm_Jp2CheckBox_Text = "JP2";
            s.CoreOptionsForm_PsdCheckBox_Text = "PSD";
            s.CoreOptionsForm_DdsCheckBox_Text = "DDS";
            s.CoreOptionsForm_TgaCheckBox_Text = "TGA";
            s.CoreOptionsForm_WebpCheckBox_Text = "WEBP";
            s.CoreOptionsForm_HeifCheckBox_Text = "HEIF";
            s.CoreOptionsForm_AvifCheckBox_Text = "AVIF";
            s.CoreOptionsForm_JxlCheckBox_Text = "JXL";
            s.CoreOptionsForm_SearchSystemCheckBox_Text = "Search system folders/files";
            s.CoreOptionsForm_SearchHiddenCheckBox_Text = "Search hidden folders/files";

            s.CoreOptionsForm_CompareTabPage_Text = "Compare";
            s.CoreOptionsForm_CheckOnEqualityCheckBox_Text = "Search image dupls";
            s.CoreOptionsForm_TransformedImageCheckBox_Text = "Search rotated and mirror image dupls";
            s.CoreOptionsForm_ShiftedImageCheckBox_Text = "Search shifted image dupls";
            s.CoreOptionsForm_SizeControlCheckBox_Text = "Control image size";
            s.CoreOptionsForm_TypeControlCheckBox_Text = "Control image type";
            s.CoreOptionsForm_RatioControlCheckBox_Text = "Control image width/height ratio";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_Text = "Algorithm of comparing of images";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_SquaredSum = "Mean square difference";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_LocalColor = "Local colour difference";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_Butteraugli = "Perceptual (Butteraugli)";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_ButteraugliAligned = "Aligned perceptual (crops, shifts)";
            s.CoreOptionsForm_ThresholdDifferenceLabeledComboBox_Text = "Threshold difference";
            s.CoreOptionsForm_ThresholdHintLabel_Text = "{0:0.##}: copies only; {1:0.##}: also variants";
            s.CoreOptionsForm_ButteraugliSizeLabeledComboBox_Text = "Size Butteraugli compares at (longest side)";
            s.CoreOptionsForm_ButteraugliExplainedCheckBox_Text = "Butteraugli: score a pair over the threshold again without resizing, sharpening and colour shifts";
            s.CoreOptionsForm_ButteraugliPeakCheckBox_Text = "Butteraugli: mark a pair whose difference sits in one place (!)";
            s.CoreOptionsForm_TileMarksCheckBox_Text = "Mark a pair whose files are identical in places but not all over (# =)";
            s.CoreOptionsForm_TilePairsCheckBox_Text = "Show such pairs over the threshold too (more variants)";
            s.CoreOptionsForm_AlignedPairsCheckBox_Text = "Aligned search: show pairs that line up over the threshold too (~, more variants)";
            s.CoreOptionsForm_MinimalImageSizeLabeledIntegerEdit_Text = "Minimal image width/height";
            s.CoreOptionsForm_MaximalImageSizeLabeledIntegerEdit_Text = "Maximal image width/height";
            s.CoreOptionsForm_CompareInsideOneSearchPathCheckBox_Text = "Compare images from one path of search with one another";
            s.CoreOptionsForm_RememberThresholdsCheckBox_Text = "Remember the threshold of each algorithm";
            s.CoreOptionsForm_SkipHardlinksCheckBox_Text = "Do not compare hardlinked duplicates";
            s.CoreOptionsForm_CompareInsideOneFolderCheckBox_Text = "Compare images inside one directory";

            s.CoreOptionsForm_DefectTabPage_Text = "Defects";
            s.CoreOptionsForm_CheckOnDefectCheckBox_Text = "Check on defect";
            s.CoreOptionsForm_CheckOnBlockinessCheckBox_Text = "Check on blockiness";
            s.CoreOptionsForm_BlockinessThresholdLabeledComboBox_Text = "Blockiness threshold";
            s.CoreOptionsForm_CheckOnBlockinessOnlyNotJpegCheckBox_Text = "Check on blockiness only on not Jpeg";
            s.CoreOptionsForm_CheckOnBlurringCheckBox_Text = "Check on blurring";
            s.CoreOptionsForm_BlurringThresholdLabeledComboBox_Text = "Blurring threshold";
            s.CoreOptionsForm_ReadJpegHistoryCheckBox_Text = "Find JPEG and WebP re-encodes (LL: lossless)";

            s.CoreOptionsForm_AdvancedTabPage_Text = "Advanced";
            s.CoreOptionsForm_DeleteToRecycleBinCheckBox_Text = "Delete to recycle bin";
            s.CoreOptionsForm_MistakeDataBaseCheckBox_Text = "Remember mistakes";
            s.CoreOptionsForm_RatioResolutionLabeledComboBox_Text = "Image width/height ratio precision";
            s.CoreOptionsForm_CompareThreadCountLabeledComboBox_Text = "Compare thread count";
            s.CoreOptionsForm_CompareThreadCountLabeledComboBox_Description_0 = "Auto";
            s.CoreOptionsForm_CollectThreadCountLabeledComboBox_Text = "Load thread count";
            s.CoreOptionsForm_CollectThreadCountLabeledComboBox_Description_0 = "Auto";
            s.CoreOptionsForm_ReducedImageSizeLabeledComboBox_Text = "Normalized image size (Mean square, SSIM)";
            s.CoreOptionsForm_UndoQueueSizeLabeledIntegerEdit_Text = "Queue size of undo";
            s.CoreOptionsForm_ResultCountMaxLabeledIntegerEdit_Text = "Maximal count of results";
            s.CoreOptionsForm_IgnoreFrameWidthLabeledComboBox_Text = "Width of ignored frame of image";
            s.CoreOptionsForm_TransparentAsShownCheckBox_Text = "Improve transparent image comparison";
            s.CoreOptionsForm_IgnoreTransparentCheckBox_Text = "Ignore areas with transparency in both images";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Text = "Smallest findable crop (aligned search)";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Auto = "Auto: limited by memory and time";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level1 = "1/50 of image, 0.7 GB per 10k files";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level2 = "1/70 of image, 1.4 GB per 10k files";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level3 = "1/90 of image, 2.8 GB per 10k files";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level4 = "1/100 of image, 4.4 GB per 10k files";
            s.CoreOptionsForm_AlignedTimeLimitLabeledIntegerEdit_Text = "Time limit for aligning images, minutes (0 = none)";
            s.CoreOptionsForm_UseLibJpegTurboCheckBox_Text = "Use libjpeg-turbo";
            s.CoreOptionsForm_ButteraugliCacheSizeLabeledIntegerEdit_Text = "RAM limit for Butteraugli's images, MB (0: none)";
            s.CoreOptionsForm_ButteraugliCachePercentLabeledIntegerEdit_Text = "RAM limit for Butteraugli's images, % of free";

            s.CoreOptionsForm_HighlightTabPage_Text = "Highlight";
            s.CoreOptionsForm_HighlightDifferenceCheckBox_Text = "Highlight differences";
            s.CoreOptionsForm_DifrentValue_Text = "Value of difference";
            s.CoreOptionsForm_NotHighlightIfFragmentsMoreThemCheckBox_Text = "Not highlight differences if fragments more than:";
            s.CoreOptionsForm_MaxFragmentsForDisableHighlightLabeledIntegerEdit_Text = "Maximum fragments for disable highlight";
            s.CoreOptionsForm_HighlightAllDifferencesCheckBox_Text = "Highlight all differences";
            s.CoreOptionsForm_MaxFragmentsForHighlightLabeledIntegerEdit_Text = "Maximum amount of fragments for highlight";
            s.CoreOptionsForm_AmountOfFragmentsOnXLabeledIntegerEdit_Text = "Amount of fragments on X";
            s.CoreOptionsForm_AmountOfFragmentsOnYLabeledIntegerEdit_Text = "Amount of fragments on Y";
            s.CoreOptionsForm_NormalizedSizeOfImageLabeledIntegerEdit_Text = "Normalized size of image";
            s.CoreOptionsForm_PenThicknessLabeledIntegerEdit_Text = "Pen thickness";
            s.CoreOptionsForm_IgnoreCompressionNoiseCheckBox_Text = "Ignore compression noise (slower), from";
            s.CoreOptionsForm_PerceptualThresholdValue_Text = "";

            s.CoreOptionsForm_ImageDiffTabPage_Text = "Image Difftool";
            s.CoreOptionsForm_ImageDiffExecutablePathLabeledStringEdit_Text = "Executable path:";
            s.CoreOptionsForm_ImageDiffExecutableArgumentsLabeledStringEdit_Text = "Executable arguments (given by \"%1\" \"%2\"):";
            s.CoreOptionsForm_ImageDiff2ExecutablePathLabeledStringEdit_Text = "Second tool, executable path:";
            s.CoreOptionsForm_ImageDiff2ExecutableArgumentsLabeledStringEdit_Text = "Second tool, executable arguments (given by \"%1\" \"%2\"):";

            s.CorePathsForm_Text = "Paths";
            s.CorePathsForm_SearchTabPage_Text = "Search";
            s.CorePathsForm_IgnoreTabPage_Text = "Ignore";
            s.CorePathsForm_ValidTabPage_Text = "Valid";
            s.CorePathsForm_DeleteTabPage_Text = "Delete";
            s.CorePathsForm_AddFolderButton_Text = "Add Folder";
            s.CorePathsForm_AddFilesButton_Text = "Add Files";
            s.CorePathsForm_ChangeButton_Text = "Change";
            s.CorePathsForm_RemoveButton_Text = "Remove";
            s.CorePathsForm_IgnoreFilenameFilter_Text = "Filename Filter (Regex):";
            s.CorePathsForm_SearchCheckedListBox_ToolTip_Text = "Checked box mean search inside subdirectories this directories.";

            s.ProgressUtils_Completed = "{0}% completed";
            s.ProgressUtils_5HoursRemaining = "{0} hours remaining";
            s.ProgressUtils_2HoursRemaining = "{0} hours remaining";
            s.ProgressUtils_5MinutesRemaining = "{0} minutes remaining";
            s.ProgressUtils_2MinutesRemaining = "{0} minutes remaining";
            s.ProgressUtils_5SecondsRemaining = "{0} seconds remaining";

            s.ProgressForm_DeleteDefect = "Deletion of defect pictures in selected results";
            s.ProgressForm_DeleteFirst = "Deletion of first pictures in selected results";
            s.ProgressForm_DeleteSecond = "Deletion of second pictures in selected results";
            s.ProgressForm_DeleteBoth = "Deletion of all duplicated pictures in selected results";
            s.ProgressForm_PerformHint = "Automatic processing of selected results";
            s.ProgressForm_Mistake = "Marking of selected results as a mistakes";
            s.ProgressForm_RenameCurrent = "Renaming/replacing of images";
            s.ProgressForm_RefreshResults = "Refresh of results";
            s.ProgressForm_Undo = "Action undoing";
            s.ProgressForm_Redo = "Action redoing";

            s.SearchExecuterForm_Result = "Result processing";
            s.SearchExecuterForm_Search = "Search";
            s.SearchExecuterForm_AlignedPlan = "crops down to ~{0}, ~{1} total";
            s.SearchExecuterForm_Aligning = "Finding crops down to ~{0}: ~{1} left";
            s.SearchExecuterForm_Stopped = "Stopping of search";
            s.SearchExecuterForm_ResultLimitMessage = "The search stopped at {0} results, due to {1} > {2} > {3}.\nRaise the limit and search again in case it missed more duplicates.";
            s.SearchExecuterForm_MinimizeToTaskbarButton_Text = "Minimize";
            s.SearchExecuterForm_MinimizeToSystrayButton_Text = "Background Mode";

            s.AlignedMemoryForm_Text = "Not enough memory for the smallest crops";
            s.AlignedMemoryForm_Size = "Search size: {0:N0} files.";
            s.AlignedMemoryForm_Needed = "RAM needed: ~{0} (for minimum crop size ~{1}).";
            s.AlignedMemoryForm_NeededLowest = "RAM needed: ~{0} (for lightest setting: minimum crop size ~{1}).";
            s.AlignedMemoryForm_Free = "RAM free for this search: {0} (after a reserve for Windows and other programs).";
            s.AlignedMemoryForm_Instead = "Searching for minimum crop size ~{0} instead (~{1} needed).";
            s.AlignedMemoryForm_ContinuesForced = "Search will continue at your setting, but Windows may move memory to disk.\nThis may slow the search and other programs, and some programs, this one included, may fail.";
            s.AlignedMemoryForm_ContinuesLowest = "Search will continue, but Windows may move memory to disk.\nThis may slow the search and other programs, and some programs, this one included, may fail.";
            s.AlignedMemoryForm_Choices = "To find the smaller crops, you can:\n\u2022 let this search finish, review results, delete or move files, then repeat this search with fewer images;\n\u2022 stop the search, then search fewer folders at a time;\n\u2022 stop the search, close other programs to free memory, then search again.";
            s.AlignedMemoryForm_ChoicesForced = "You can:\n\u2022 let this search finish slowly;\n\u2022 stop the search, then search fewer folders at a time;\n\u2022 stop the search, close other programs to free memory, then search again;\n\u2022 stop the search, set Options > Advanced > Smallest findable crop to Auto, then search again.";
            s.AlignedMemoryForm_ChoicesLowest = "You can:\n\u2022 let this search finish slowly;\n\u2022 stop the search, then search fewer folders at a time;\n\u2022 stop the search, close other programs to free memory, then search again.";
            s.AlignedMemoryForm_TimeText = "Not enough time for the smallest crops";
            s.AlignedMemoryForm_TimeNeeded = "Time needed to align the images: ~{0} (for minimum crop size ~{1}).";
            s.AlignedMemoryForm_TimeNeededLowest = "Time needed to align the images: ~{0} (for lightest setting: minimum crop size ~{1}).";
            s.AlignedMemoryForm_TimeLimit = "Time limit: {0} (Options > Advanced > Time limit for aligning images).";
            s.AlignedMemoryForm_TimeInstead = "Searching for minimum crop size ~{0} instead (~{1} needed).";
            s.AlignedMemoryForm_TimeContinuesForced = "Search will continue at your setting.";
            s.AlignedMemoryForm_TimeContinuesLowest = "Search will continue at the lightest setting.";
            s.AlignedMemoryForm_TimeChoices = "To find the smaller crops, you can:\n\u2022 let this search finish, review results, delete or move files, then repeat this search with fewer images;\n\u2022 stop the search, then search fewer folders at a time;\n\u2022 stop the search, raise the time limit, then search again.";
            s.AlignedMemoryForm_TimeChoicesForced = "You can:\n\u2022 let this search finish;\n\u2022 stop the search, then search fewer folders at a time;\n\u2022 stop the search, set Options > Advanced > Smallest findable crop to Auto, then search again.";
            s.AlignedMemoryForm_TimeChoicesLowest = "You can:\n\u2022 let this search finish;\n\u2022 stop the search, then search fewer folders at a time.";
            s.AlignedMemoryForm_Gigabytes = "{0:0.0} GB";
            s.AlignedMemoryForm_StopButton_Text = "Stop search";
            s.AlignedMemoryForm_CloseButton_Text = "Close";
            s.AlignedMemoryForm_Level1 = "1/50";
            s.AlignedMemoryForm_Level2 = "1/70";
            s.AlignedMemoryForm_Level3 = "1/90";
            s.AlignedMemoryForm_Level4 = "1/100";
            s.AlignedSearch_Minutes = "{0} min";
            s.AlignedSearch_Hours = "{0} h {1} min";
            s.AlignedSearch_Days = "{0} d {1} h";

            s.ResultsPreviewBase_NextButton_ToolTip_Text = "Go to the next result";
            s.ResultsPreviewBase_PreviousButton_ToolTip_Text = "Go to the previous result";

            s.ResultsPreviewDuplPair_DeleteFirstButton_ToolTip_Text = "Delete first picture";
            s.ResultsPreviewDuplPair_DeleteSecondButton_ToolTip_Text = "Delete second picture";
            s.ResultsPreviewDuplPair_DeleteBothButton_ToolTip_Text = "Delete both pictures";
            s.ResultsPreviewDuplPair_RenameFirstToSecondButton_ToolTip_Text = "Replace second picture by the first picture";
            s.ResultsPreviewDuplPair_RenameSecondToFirstButton_ToolTip_Text = "Replace first picture by the second picture";
            s.ResultsPreviewDuplPair_MistakeButton_ToolTip_Text = "Mark current result as a mistake";
            s.ResultsPreviewDuplPair_OpenBothFoldersButton_ToolTip_Text = "Open both containing folders";
            s.ResultsPreviewDuplPair_OpenBothImagesButton_ToolTip_Text = "Open both images";
            s.ResultsPreviewDuplPair_ExternDiffImagesButton_ToolTip_Text = "Open image difference with external tool";
            s.ResultsPreviewDuplPair_ExternDiffImages2Button_ToolTip_Text = "Open image difference with the second external tool";

            s.ResultsPreviewDefect_DeleteButton_ToolTip_Text = "Delete picture";
            s.ResultsPreviewDefect_MistakeButton_ToolTip_Text = "Mark current result as a mistake";

            s.ResultRowSetter_DefectIcon_ToolTip_Text = "Defect picture";
            s.ResultRowSetter_DuplPairIcon_ToolTip_Text = "Dubbed picture pair";

            s.ResultRowSetter_UnknownDefectIcon_ToolTip_Text = "Unknown defect";
            s.ResultRowSetter_JpegEndMarkerIsAbsentIcon_ToolTip_Text = "JPEG file end marker is absent";
            s.ResultRowSetter_blockinessIcon_ToolTip_Text = "Image with blockiness";
            s.ResultRowSetter_blurringIcon_ToolTip_Text = "Blurred image";

            s.ResultRowSetter_DeleteDefectIcon_ToolTip_Text = "Delete picture";
            s.ResultRowSetter_DeleteFirstIcon_ToolTip_Text = "Delete first picture";
            s.ResultRowSetter_DeleteSecondIcon_ToolTip_Text = "Delete second picture";
            s.ResultRowSetter_RenameFirstToSecondIcon_ToolTip_Text = "Replace second picture by the first picture";
            s.ResultRowSetter_RenameSecondToFirstIcon_ToolTip_Text = "Replace first picture by the second picture";

            s.ResultRowSetter_Turn_0_Icon_ToolTip_Text = "Original";
            s.ResultRowSetter_Turn_90_Icon_ToolTip_Text = "Rotated on 90°";
            s.ResultRowSetter_Turn_180_Icon_ToolTip_Text = "Rotated on 180°";
            s.ResultRowSetter_Turn_270_Icon_ToolTip_Text = "Rotated on 270°";
            s.ResultRowSetter_MirrorTurn_0_Icon_ToolTip_Text = "Horizontally flipped";
            s.ResultRowSetter_MirrorTurn_90_Icon_ToolTip_Text = "Horizontally flipped and rotated on 90°";
            s.ResultRowSetter_MirrorTurn_180_Icon_ToolTip_Text = "Horizontally flipped and rotated on 180°";
            s.ResultRowSetter_MirrorTurn_270_Icon_ToolTip_Text = "Horizontally flipped and rotated on 270°";

            s.ResultRowSetter_Difference_HardLink_ToolTip_Text = "Hard links: both names are one file";
            s.ResultRowSetter_Difference_ByteIdentical_ToolTip_Text = "Identical files";
            s.SelectableLabel_Copy_Text = "Copy";
            s.ResultCountsPanel_CurrentShort_Text = "Cur.";
            s.ResultCountsPanel_SelectedShort_Text = "Select.";
            s.ResultRowSetter_Difference_PixelIdentical_ToolTip_Text = "Identical images, the files differ";
            s.ResultRowSetter_Difference_Explained_ToolTip_Format = "{0} without resizing, sharpening and colour shifts; {1} as the files are";
            s.ResultRowSetter_Difference_Peak_ToolTip_Format = "{0}\n! The difference sits in one place ({1} above the rest of the picture's differences): look for a small edit";
            s.ResultRowSetter_Difference_Part_ToolTip_Format = "{0}\n# {1} % of the picture is identical in both files and the rest is not: a part was edited";
            s.ResultRowSetter_Difference_Shared_ToolTip_Format = "{0}\n= {1} % of the picture is identical in both files: the rest was edited, or the file was saved again with the same settings";
            s.ResultRowSetter_Difference_Laid_ToolTip_Format = "{0}\nMeasured on what both pictures show, laid over each other: one is a crop, or is shifted";
            s.ResultRowSetter_Difference_Over_ToolTip_Format = "{0}\n~ Over the threshold, but the two line up: one picture recoloured, marked or edited, or a crop of such a one";

            s.ResultsFilter_Title_Text = "Pairs shown";
            s.ResultsFilter_ToolTip_Text = "Pairs shown: all, those without a variant mark (! # = ~), or those with one";
            s.ResultsFilter_All_Text = "All";
            s.ResultsFilter_Unmarked_Text = "Unmarked";
            s.ResultsFilter_Marked_Text = "Marked";
            s.ResultsFilter_Count_Format = "{0}: {1} of {2}";

            s.ResultsListView_Type_Column_Text = "Type";
            s.ResultsListView_Group_Column_Text = "Group";
            s.ResultsListView_GroupSize_Column_Text = "Size of group";
            s.ResultsListView_Difference_Column_Text = "Difference";
            s.ResultsListView_Defect_Column_Text = "Defect type";
            s.ResultsListView_Transform_Column_Text = "Transformation";
            s.ResultsListView_Hint_Column_Text = "Hint";
            s.ResultsListView_ColumnWidth_Text = "Width, px";

            s.ResultsListView_FileName_Column_Text = "Name";
            s.ResultsListView_FileDirectory_Column_Text = "In folder";
            s.ResultsListView_ImageSize_Column_Text = "Dimensions";
            s.ResultsListView_ImageType_Column_Text = "Image type";
            s.ResultsListView_Blockiness_Column_Text = "Blockiness";
            s.ResultsListView_Blurring_Column_Text = "Blurring";
            s.ResultsListView_FileSize_Column_Text = "Size";
            s.ResultsListView_FileTime_Column_Text = "Date modified";

            s.ResultsListView_FirstFileName_Column_Text = "1: Name";
            s.ResultsListView_FirstFileDirectory_Column_Text = "1: In folder";
            s.ResultsListView_FirstImageSize_Column_Text = "1: Dimensions";
            s.ResultsListView_FirstImageType_Column_Text = "1: Image type";
            s.ResultsListView_FirstBlockiness_Column_Text = "1: Blockiness";
            s.ResultsListView_FirstBlurring_Column_Text = "1: Blurring";
            s.ResultsListView_FirstFileSize_Column_Text = "1: Size";
            s.ResultsListView_FirstFileTime_Column_Text = "1: Date modified";
            s.ResultsListView_SecondFileName_Column_Text = "2: Name";
            s.ResultsListView_SecondFileDirectory_Column_Text = "2: In folder";
            s.ResultsListView_SecondImageSize_Column_Text = "2: Dimensions";
            s.ResultsListView_SecondImageType_Column_Text = "2: Image type";
            s.ResultsListView_SecondBlockiness_Column_Text = "2: Blockiness";
            s.ResultsListView_SecondBlurring_Column_Text = "2: Blurring";
            s.ResultsListView_SecondFileSize_Column_Text = "2: Size";
            s.ResultsListView_SecondFileTime_Column_Text = "2: Date modified";
            s.ResultsListView_Quality_Column_Text = "Quality";
            s.ResultsListView_FirstQuality_Column_Text = "1: Quality";
            s.ResultsListView_SecondQuality_Column_Text = "2: Quality";
            s.ResultsListView_Restore_Column_Text = "Restore";
            s.ResultsListView_FirstRestore_Column_Text = "1: Restore";
            s.ResultsListView_SecondRestore_Column_Text = "2: Restore";
            s.ResultsListView_Restore_Column_ToolTip_Text = "What a JPEG is worth once restored: the quality of a plain 4:4:4 JPEG\nas close to the original, estimated from the file itself.\nRestorers, best first:\nSwinIR (slowest) \u2248 FBCNN \u22D9 jpegQS \u2265 other non-ML methods.\nThe figure is for the better of SwinIR and FBCNN on that file, both\nkept to what the file stores: SwinIR is ahead only below about quality 60.\nThe program shows FBCNN's picture (View, Show JPEGs restored).\nAn estimate: within 2.5 points for half of the files, 12 or more off\nfor one in ten, and worst at low qualities.\nq83?: an estimate that is less sure for this file. About one such\nfigure in five is 15 or more off, one in seventy of the others.\nIt can lie under the file's own number: a 4:2:0 file whose colour edges\nsuffered is worth less than its number says, restored or not.\n~q63: a lossy file nothing restores, as the JPEG quality it equals,\nshown beside a file with a figure.\nEmpty: not a JPEG; a JPEG re-saved from a stronger one, whose earlier\ndamage stays; or not estimated (Find JPEG and WebP re-encodes is off).\nRed: the worse of the pair once restored, where the two lie further\napart than both figures can be off: more for a q83?, 10 for a ~q63.\nA restored JPEG stays under a lossless file.";
            s.ImagePreviewPanel_Upscaled_ToolTip_Text = "Most likely blown up from a picture the other's size or slightly larger:\nreduced to the other's size, its strongest lines come out softer.\nSo it holds about the other's detail; its compression may still be better.\nLine detail {0:F2} (under 0.865 counts)";
            s.ImagePreviewPanel_Reduced_ToolTip_Text = "Reduced to this size, the other, larger picture's strongest lines\nare as sharp as this one's: a genuine larger copy, or an upscale\nsharpened afterwards or made by an AI upscaler.\nLine detail {0:F2} (0.865 and over counts)";
            s.ImagePreviewPanel_UpscaledResdet_ToolTip_Text = "It also shows a resize from the other's size, across and down:";
            s.ImagePreviewPanel_UpscaledResdetOnly_ToolTip_Text = "Most likely blown up from the other's size.\nIt shows a resize from it, across and down:";
            s.ImagePreviewPanel_Source_ToolTip_Text = "The other, larger picture was most likely blown up from this one's size.\nIt shows a resize from it, across and down:";
            s.ImagePreviewPanel_SourceCopies_ToolTip_Text = "Larger copies were likely blown up from this one's size:\n{0} of them show a resize from it, across or down.\nIn the other one:";
            s.ImagePreviewPanel_LikelySource_ToolTip_Text = "The other, larger picture may have been blown up from this one's size.\nIt shows a resize from it on one side only:";
            s.ImagePreviewPanel_ScaleSize_ToolTip_Text = "size looked for: {0:F0} × {1:F0}\n(the whole larger picture at the smaller's scale)";
            s.ImagePreviewPanel_ScaleResdet_ToolTip_Text = "the larger's spectrum: resdet's confidence {0:F2} across, {1:F2} down\n(0.60 and over counts)";
            s.ImagePreviewPanel_ScaleEcho_ToolTip_Text = "resdet's size falls where the larger JPEG's own 8-pixel blocks\nalso leave traces, so there it counts only from 0.75";
            s.ImagePreviewPanel_ScaleGrid_ToolTip_Text = "the 8-pixel blocks of a JPEG at the smaller's size show in the larger:\nstrength {0:F1} across, {1:F1} down (5.0 and over counts)";
            s.ImagePreviewPanel_ScalePending_ToolTip_Text = "Being measured: a mark may follow in a moment";
            s.ImagePreviewPanel_Original_ToolTip_Text = "Most likely not blown up: its fine detail is what a picture saved\nat its own size has. In tests, 1 in 100 upscales got this mark, and\nonly about half of the genuine pictures: one without it is not\nsuspect for that.\nScore {0:F2} (-1.83 and under counts)";
            s.ImagePreviewPanel_AiUpscaled_ToolTip_Text = "Enlarged by an AI upscaler: its lines are drawn anew, clean where\na picture of this size has noise or compression damage.\nIn tests, 1 in 1000 pictures never enlarged got this mark too.\nScore {0:F1} (over 12.2 counts)";
            s.ImagePreviewPanel_AiUpscaledLikely_ToolTip_Text = "Perhaps enlarged by an AI upscaler: its lines look drawn anew.\nIn tests, 1 in 100 pictures never enlarged got this mark too.\nScore {0:F1} (over 5.5 counts, over 12.2 surely)";
            s.ResultsPreviewDuplPair_RestoreJpegsButton_ToolTip_Text = "Show JPEGs restored: without their compression damage, the files unchanged";
            s.MainMenu_View_RestoreJpegsMenuItem_Text = "Show JPEGs restored";
            s.MainMenu_View_RestoreJpegsMenuItem_Missing_Text = "The networks' files are missing: fbcnn_color.onnx and fbcnn_gray_double.onnx in {0}";
            s.ImagePreviewPanel_Restoring_Text = "restoring {0} %";
            s.ImagePreviewPanel_Restoring_ToolTip_Text = "The file is shown as it is until its restored picture is ready";
            s.ImagePreviewPanel_Restored_Text = "restored";
            s.ImagePreviewPanel_Restored_ToolTip_Text = "Shown without its JPEG damage, as a neural network judges it: faint detail can be wrong.\nThe picture looks like quality {0}; the file is saved at about {1}.";
            s.ImagePreviewPanel_RestoredHeld_ToolTip_Text = "Kept within what the file stores.";
            s.ImagePreviewPanel_RestoredNotHeld_ToolTip_Text = "It was probably saved before at a lower quality. The file stores that damage as if it were picture, so the restored picture isn't kept to it.";
            s.ImagePreviewPanel_RestoredOnProcessor_ToolTip_Text = "Done by the processor: the graphics card couldn't be used.";
            s.ImagePreviewPanel_NotRestored_Text = "as it is";
            s.ImagePreviewPanel_NotRestored_ToolTip_Text = "Only JPEG files are restored, grey or ordinary colour ones of up to {0} megapixels";
            s.ImagePreviewPanel_Quality_ToolTip_Text ="How the file stores the image:\nlossless;\npalette: lossless, 256 colours or fewer\n(the picture as made, or a copy with its colours reduced);\nq85: a JPEG's quality, from its quantisation table\n(~q85 when the table is a program's own);\nWebP q75, AVIF q60, HEIC q70: the quality on that format's own scale,\nwhich is not a JPEG's (beside a JPEG, WebP q75 is about q60,\nAVIF q60 and HEIC q50 about q75).\nAn AVIF's number means the same only among files whose encoders\nset the steps the same way; other AVIFs are compared like two formats;\nJXL q90: a lossy JPEG XL's quality on cjxl's scale, from the distance\nin its headers (JXL ~q90 where that is less sure);\nq85 in JXL: a JPEG kept in a JPEG XL file without further loss\n(~q85 in JXL when only the first steps of its tables can be read);\nlossy?: another lossy file, quality not read.\nq50 in q90, q60 in LL (lossless): the pixels show an earlier\nJPEG save at q50 or q60, which counts.\nWebP in LL: a lossless file made from a lossy WebP (or an AVIF),\nWebP? where that is less sure. Certain when the picture has only\ncolours a WebP can hold: it then counts as lossy. Otherwise a trained\ndetector's guess, wrong for about one picture in a hundred (WebP?) or\na thousand (WebP): such a WebP is marked neither as the worse nor as\nthe better one. Neither names a quality, and some are missed.\nA JPEG's damage can partly be undone afterwards (the Restore column):\nthe red mark between two formats is an estimate, made only where\nthe two are far apart; otherwise compare the pictures.\nA re-saved JPEG keeps most of the earlier save's damage.\nq90 4:2:0\u2248q78 beside q88 4:4:4: two JPEGs that store colour at different\nresolutions (4:4:4 in full, 4:2:2 at half, 4:2:0 at a quarter).\nAfter \u2248: what the file counts as between the two. For a 4:2:0 file\nit is estimated from the file itself: little under its number\nfor a photograph, far under for a small picture with hard colour edges.\nA 4:2:2 file counts as 3 points lower, a re-saved 4:2:0 file as 6";

            s.ResultsListViewContextMenu_DeleteDefectItem_Text = "Delete defect pictures in selected results";
            s.ResultsListViewContextMenu_DeleteFirstItem_Text = "Delete first pictures in selected results";
            s.ResultsListViewContextMenu_DeleteSecondItem_Text = "Delete second pictures in selected results";
            s.ResultsListViewContextMenu_DeleteBothItem_Text = "Delete all duplicated pictures in selected results";
            s.ResultsListViewContextMenu_RenameFirstToSecondIcon_ToolTip_Text = "Replace second pictures by the first pictures in selected results";
            s.ResultsListViewContextMenu_RenameSecondToFirstIcon_ToolTip_Text = "Replace first pictures by the second pictures in selected results";
            s.ResultsListViewContextMenu_RenameFirstLikeSecondButton_ToolTip_Text = "Rename first pictures as the second pictures in selected results";
            s.ResultsListViewContextMenu_RenameSecondLikeFirstButton_ToolTipText = "Rename second pictures as the first pictures in selected results";
            s.ResultsListViewContextMenu_MoveFirstToSecondButton_ToolTipText = "Move first pictures to the second pictures in selected results";
            s.ResultsListViewContextMenu_MoveSecondToFirstButton_ToolTipText = "Move second pictures to the first pictures in selected results";
            s.ResultsListViewContextMenu_MistakeItem_Text = "Mark selected results as a mistakes";
            s.ResultsListViewContextMenu_PerformHintItem_Text = "Process selected results automatically";

            s.MainStatusStrip_TotalLabel_Text = "Total: ";
            s.MainStatusStrip_Shown_Format = "{0} of {1}";
            s.MainStatusStrip_CurrentLabel_Text = "Current: ";
            s.MainStatusStrip_SelectedLabel_Text = "Selected: ";
            s.MainStatusStrip_ScaleMarksLabel_Text = "Scale marks: ";
            s.MainStatusStrip_PictureMarksLabel_Text = "Picture marks: ";

            s.MainMenu_FileMenuItem_Text = "File";
            s.MainMenu_File_OpenProfileMenuItem_Text = "Open search profile";
            s.MainMenu_File_SaveProfileAsMenuItem_Text = "Save search profile as";
            s.MainMenu_File_LoadProfileOnLoadingMenuItem_Text = "Load profile on loading";
            s.MainMenu_File_SaveProfileOnClosingMenuItem_Text = "Save profile on closing";
            s.MainMenu_File_ExitMenuItem_Text = "Exit";

            s.MainMenu_EditMenuItem_Text = "Edit";
            s.MainMenu_Edit_UndoMenuItem_Text = "Undo (Ctrl-Z)";
            s.MainMenu_Edit_RedoMenuItem_Text = "Redo (Ctrl-Y)";
            s.MainMenu_Edit_SelectAllMenuItem_Text = "Select all (Ctrl-A)";

            s.MainMenu_ViewMenuItem_Text = "View";
            s.MainMenu_View_ToolMenuItem_Text = "Tool bar";
            s.MainMenu_View_StatusMenuItem_Text = "Status bar";
            s.MainMenu_View_SelectColumnsMenuItem_Text = "Select columns";
            s.MainMenu_View_HotKeysMenuItem_Text = "Hot keys";
            s.MainMenu_View_StretchSmallImagesMenuItem_Text = "Stretch small images";
            s.MainMenu_View_ProportionalImageSizeMenuItem_Text = "Proportional size of images";
            s.MainMenu_View_ResultCountsMenuItem_Text = "Status on middle toolbar";
            s.MainMenu_View_AlignImagesToDividerMenuItem_Text = "Align images to the divider";
            s.ResultCountsPanel_ScaleMarksShort_Text = "Marks";

            s.ScaleMarks_Counts_Text = "{0:N0} of {1:N0} pairs measured";
            s.PictureMarks_Counts_Text = "{0:N0} of {1:N0} pictures read";
            s.ScaleMarks_Left_Text = "about {0} left";
            s.ScaleMarks_UnderMinuteLeft_Text = "under a minute left";
            s.ScaleMarks_Hours_Text = "{0} h {1} min";
            s.ScaleMarks_HoursShort_Text = "{0:0.#} h";
            s.ScaleMarks_Minutes_Text = "{0} min";
            s.MainMenu_View_ShowNeighbourImageMenuItem_Text = "Show neighbour images";
            s.MainMenu_View_ScaleMarksMenuItem_Text = "Mark blown-up copies and their sources (\u25B2 \u25BC \u25CF ~)";
            s.MainMenu_View_OriginalMarksMenuItem_Text = "Mark pictures not blown up (o)";
            s.MainMenu_View_AiMarksMenuItem_Text = "Mark AI upscales (AI, AI?)";
            s.MainMenu_View_AiMarksMenuItem_Missing_Text = "The network's file is missing: ai_upscale.onnx in {0}";

            s.MainMenu_SearchMenuItem_Text = "Search";
            s.MainMenu_Search_StartMenuItem_Text = "Start search";
            s.MainMenu_Search_RefreshResultsMenuItem_Text = "Refresh results";
            s.MainMenu_Search_RefreshImagesMenuItem_Text = "Delete irrelevant records from a database of image";
            s.MainMenu_Search_PathsMenuItem_Text = "Paths";
            s.MainMenu_Search_OptionsMenuItem_Text = "Options";
            s.MainMenu_Search_OnePathMenuItem_Text = "One search path";
            s.MainMenu_Search_UseImageDataBaseMenuItem_Text = "Use database of image";
            s.MainMenu_Search_CheckResultsAtLoadingMenuItem_Text = "Check the results at loading";
            s.MainMenu_Search_CheckMistakesAtLoadingMenuItem_Text = "Check the database of mistakes at loading";

            s.MainMenu_HelpMenuItem_Text = "Help";
            s.MainMenu_Help_HelpMenuItem_Text = "Help";
            s.MainMenu_Help_AboutProgramMenuItem_Text = "About program...";
            s.MainMenu_Help_CheckingForUpdatesMenuItem_Text = "Checking for updates";

            s.MainMenu_NewVersionMenuItem_Text = "New Version";
            s.MainMenu_NewVersionMenuItem_Tooltip = "AntiDupl.NET-{0} is available on the website!";

            s.SelectHotKeysForm_InvalidHotKeyToolTipText = "This hot key combination is already used for another purpose.";

            s.LanguageMenuItem_Text = "Language";

            s.ViewModeMenuItem_Text = "View mode of results";
            s.ViewModeMenuItem_VerticalPairTableMenuItem_Text = "Table of vertical pairs";
            s.ViewModeMenuItem_HorizontalPairTableMenuItem_Text = "Table of horizontal pairs";
            s.ViewModeMenuItem_GroupedThumbnailsMenuItem_Text = "Grouped thumbnails";

            s.ColorModeMenuItem_Text = "Theme";
            s.ColorModeMenuItem_SystemMenuItem_Text = "As in Windows";
            s.ColorModeMenuItem_LightMenuItem_Text = "Light";
            s.ColorModeMenuItem_DarkMenuItem_Text = "Dark";
            s.ColorModeMenuItem_RestartMessage = "The theme changes the next time the program starts.";

            s.ImagePreviewContextMenu_CopyPathItem_Text = "Copy path";
            s.ImagePreviewContextMenu_CopyFileNameItem_Text = "Copy image name";
            s.ImagePreviewContextMenu_OpenImageItem_Text = "Open image";
            s.ImagePreviewContextMenu_OpenFolderItem_Text = "Open containing folder";
            s.ImagePreviewContextMenu_AddToIgnore_Text = "Add to the ignored";
            s.ImagePreviewContextMenu_AddToIgnoreDirectory_Text = "Add directory to the ignored";
            s.ImagePreviewContextMenu_RenameImageItem_Text = "Rename image";
            s.ImagePreviewContextMenu_RenameImageLikeNeighbour_Text = "Rename like neighbour";
            s.ImagePreviewContextMenu_MoveImageToNeighbourItem_Text = "Move image to neighbour";
            s.ImagePreviewContextMenu_MoveAndRenameImageToNeighbourItem_Text = "Move and rename image to neighbour";
            s.ImagePreviewContextMenu_MoveGroupToNeighbourItem_Text = "Move group of image in neighbour directory";
            s.ImagePreviewContextMenu_RenameGroupAsNeighbourItem_Text = "Rename group of image as neighbour image";

            s.ImagePreviewPanel_EXIF_Text = "EXIF";
            s.ImagePreviewPanel_EXIF_Tooltip_ImageDescription = "Description: ";
            s.ImagePreviewPanel_EXIF_Tooltip_EquipMake = "Equipment Make: ";
            s.ImagePreviewPanel_EXIF_Tooltip_EquipModel = "Equipment Model: ";
            s.ImagePreviewPanel_EXIF_Tooltip_SoftwareUsed = "Software: ";
            s.ImagePreviewPanel_EXIF_Tooltip_DateTime = "Date/Time: ";
            s.ImagePreviewPanel_EXIF_Tooltip_Artist = "Artist: ";
            s.ImagePreviewPanel_EXIF_Tooltip_UserComment = "Comment: ";
        }

        static private Strings Create()
        {
            Strings strings = new Strings();
            CopyTo(strings);
            return strings;
        }

        static public Strings Get()
        {
            return m_strings;
        }

        static private Strings m_strings = Create();
    }
}
